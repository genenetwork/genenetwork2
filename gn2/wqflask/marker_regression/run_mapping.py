# Copyright (C) 2013-2026 Zachary A. Sloan
# Copyright (C) 2015 Danny Arends
# Copyright (C) 2015-2017, 2019 Pjotr Prins
# Copyright (C) 2016 Lei Yan
# Copyright (C) 2018, 2023-2024 Frederick Muriuki Muriithi
# Copyright (C) 2020-2022 Bonface Munyoki
# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2024-2025 Alexander Kabui

from gn2.base.trait import GeneralTrait

from pprint import pformat as pf

import string
import math
from decimal import Decimal
import random
import sys
import datetime
import os
import collections
import uuid

import logging
logger = logging.getLogger(__name__)

import numpy as np

import pickle as pickle
import itertools

import simplejson as json

from redis import Redis
Redis = Redis()

from flask import Flask, g
from gn_libs.mysqldb import database_connection

from gn2.base.trait import GeneralTrait
from gn2.base import species
from gn2.base import webqtlConfig
from gn2.utility import webqtlUtil, helper_functions, hmac, Plot, Bunch, temp_data
from gn2.utility.redis_tools import get_redis_conn
from gn2.wqflask.marker_regression import gemma_mapping, rqtl_mapping, qtlreaper_mapping, plink_mapping
from gn2.wqflask.show_trait.SampleList import SampleList

from gn2.utility.tools import locate, get_setting, locate_ignore_error, GEMMA_COMMAND, PLINK_COMMAND, TEMPDIR
from gn2.utility.external import shell
from gn2.base.webqtlConfig import TMPDIR, GENERATED_TEXT_DIR

Redis = get_redis_conn()

GENO_DB_CHECK_BATCH = 1000   # marker names per genotype-DB presence query
# A few markers out of sync should not cost the whole results table its links:
# they are only hidden once more than this percentage of the linked markers
# cannot be resolved in the database. Every BXD-derived group currently has
# exactly one marker in its genotype file that never reached the database.
GENO_DB_MISSING_TOLERANCE_PERCENT = 20

def describe_output(output_files):
    """Say what the mapping tool left on disk, for the "no results" page."""
    if not output_files:
        return None
    name = str(output_files)
    if not name.endswith(".json"):
        name = name + ".json"
    path = name if os.path.isabs(name) else os.path.join(
        webqtlConfig.TEMPDIR, "gn2", name)
    try:
        size = os.path.getsize(path)
    except OSError:
        return f"The mapping tool's output file {path} was not written."
    if size == 0:
        return (f"The mapping tool's output file {path} is empty, so it did not "
                "compute a mapping for this trait.")
    return (f"The mapping tool wrote {path} ({size} bytes) but nothing in it "
            "could be read as a mapping result.")


class RunMapping:

    def __init__(self, start_vars, temp_uuid, run_id=None):
        helper_functions.get_species_dataset_trait(self, start_vars)

        # temp_uuid identifies this run in the temporary file store
        self.temp_uuid = temp_uuid

        # Needed to zoom in or remap temp traits like PCA traits
        if "temp_trait" in start_vars and start_vars['temp_trait'] != "False":
            self.temp_trait = "True"
            self.group = self.dataset.group.name

        self.hash_of_inputs = start_vars['hash_of_inputs']
        self.dataid = start_vars['dataid']

        self.json_data = {}
        self.json_data['lodnames'] = ['lod.hk']
        self.run_id = run_id

        # Sometimes a group may have a genofile that only includes a subset of samples
        genofile_samplelist = []
        if 'genofile' in start_vars:
            if start_vars['genofile'] != "":
                self.genofile_string = start_vars['genofile']
                self.dataset.group.genofile = self.genofile_string.split(":")[
                    0]
                genofile_samplelist = get_genofile_samplelist(self.dataset)

        self.vals = []
        self.samples = []
        self.sample_vals = start_vars['sample_vals']
        self.vals_hash = start_vars['vals_hash']
        sample_val_dict = json.loads(self.sample_vals)
        samples = sample_val_dict.keys()

        if 'incparentsf1' in start_vars and start_vars['incparentsf1'].upper() == 'ON':
            self.incparentsf1 = "ON"
            self.dataset.group.incparentsf1 = True
            mapping_sample_list = self.dataset.group.all_samples_ordered()
            self.temp_genofile = None
            self.temp_bimbam_genofile = None
            if start_vars['method'] == "gemma":
                self.temp_bimbam_genofile = generate_bimbam_geno_with_parents_f1(self.dataset)
            elif start_vars['method'] in ("rqtl_geno", "rqtl2_geno", "reaper"):
                self.temp_genofile = generate_geno_file_with_parents_f1(self.dataset)
        else:
            self.incparentsf1 = "OFF"
            self.temp_genofile = None
            self.temp_bimbam_genofile = None
            mapping_sample_list = self.dataset.group.samplelist

        if (len(genofile_samplelist) != 0):
            if self.incparentsf1 == "ON":
                effective_genofile_samples = (self.dataset.group.parlist or []) + (self.dataset.group.f1list or []) + genofile_samplelist
            else:
                effective_genofile_samples = genofile_samplelist
            for sample in effective_genofile_samples:
                self.samples.append(sample)
                if sample in samples:
                    self.vals.append(sample_val_dict[sample])
                else:
                    self.vals.append("x")
        else:
            for sample in mapping_sample_list:
                if sample in samples:
                    self.vals.append(sample_val_dict[sample])
                    self.samples.append(sample)

        if 'n_samples' in start_vars:
            self.n_samples = start_vars['n_samples']
        else:
            self.n_samples = len([val for val in self.vals if val != "x"])

        self.mapping_method = start_vars['method']
        if "results_path" in start_vars:
            self.mapping_results_path = start_vars['results_path']
        else:
            mapping_results_filename = "_".join([self.dataset.group.name, self.mapping_method, self.vals_hash]).replace("/", "_")
            self.mapping_results_path = "{}{}.csv".format(
                webqtlConfig.GENERATED_IMAGE_DIR, mapping_results_filename)

        self.pair_scan = False
        self.manhattan_plot = False
        if 'manhattan_plot' in start_vars:
            if start_vars['manhattan_plot'].lower() != "false":
                self.color_scheme = "alternating"
                if "color_scheme" in start_vars:
                    self.color_scheme = start_vars['color_scheme']
                    if self.color_scheme == "single":
                        self.manhattan_single_color = start_vars['manhattan_single_color']
                self.manhattan_plot = True

        self.maf = start_vars['maf']  # Minor allele frequency
        if "use_loco" in start_vars:
            self.use_loco = start_vars['use_loco']
        else:
            self.use_loco = None
        self.suggestive = ""
        self.significant = ""
        if 'transform' in start_vars:
            self.transform = start_vars['transform']
        else:
            self.transform = ""
        self.score_type = "LRS"  # ZS: LRS or LOD
        self.mapping_scale = "physic"
        if "mapping_scale" in start_vars:
            self.mapping_scale = start_vars['mapping_scale']
        self.num_perm = 0
        self.perm_output = []
        self.bootstrap_results = []
        self.covariates = start_vars['covariates'] if "covariates" in start_vars else ""
        self.categorical_vars = []
        self.geno_db_exists = False

        # ZS: used for single-chromosome mapping
        self.selected_chr = -1
        if "selected_chr" in start_vars:
            # ZS: Needs to be -1 if showing full map; there's probably a better way to fix this
            if int(start_vars['selected_chr']) != -1:
                self.selected_chr = int(start_vars['selected_chr']) + 1
            else:
                self.selected_chr = int(start_vars['selected_chr'])
        if "startMb" in start_vars:
            self.startMb = start_vars['startMb']
        if "endMb" in start_vars:
            self.endMb = start_vars['endMb']
        if "graphWidth" in start_vars:
            self.graphWidth = start_vars['graphWidth']
        if "lrsMax" in start_vars:
            self.lrsMax = start_vars['lrsMax']
        if "haplotypeAnalystCheck" in start_vars:
            self.haplotypeAnalystCheck = start_vars['haplotypeAnalystCheck']
        if "startMb" in start_vars:  # This is to ensure showGenes, Legend, etc are checked the first time you open the mapping page, since startMb will only not be set during the first load
            if "permCheck" in start_vars:
                self.permCheck = "ON"
            else:
                self.permCheck = False
            self.num_perm = int(start_vars['num_perm'])

            self.LRSCheck = start_vars['LRSCheck']

            if "showSNP" in start_vars:
                self.showSNP = start_vars['showSNP']
            else:
                self.showSNP = False

            if "showHomology" in start_vars:
                self.showHomology = start_vars['showHomology']
            else:
                self.showHomology = False

            if "showGenes" in start_vars:
                self.showGenes = start_vars['showGenes']
            else:
                self.showGenes = False

            if "viewLegend" in start_vars:
                self.viewLegend = start_vars['viewLegend']
            else:
                self.viewLegend = False
        else:
            try:
                if int(start_vars['num_perm']) > 0:
                    self.num_perm = int(start_vars['num_perm'])
            except:
                self.num_perm = 0

            if self.num_perm > 0:
                self.permCheck = "ON"
            else:
                self.permCheck = False
            self.showSNP = "ON"
            self.showGenes = "ON"
            self.viewLegend = "ON"

        # self.dataset.group.get_markers()
        if self.mapping_method == "gemma":
            self.first_run = True
            self.output_files = None
            if 'output_files' in start_vars:
                self.output_files = start_vars['output_files']
            # ZS: check if first run so existing result files can be used if it isn't (for example zooming on a chromosome, etc)
            if 'first_run' in start_vars:
                self.first_run = False
            self.score_type = "-logP"
            self.manhattan_plot = True
            if self.use_loco == "True":
                marker_obs, self.output_files = gemma_mapping.run_gemma(
                    self.this_trait, self.dataset, self.samples, self.vals, self.covariates, self.use_loco, self.maf, self.first_run, self.output_files, geno_file=self.temp_bimbam_genofile)
            else:
                marker_obs, self.output_files = gemma_mapping.run_gemma(
                    self.this_trait, self.dataset, self.samples, self.vals, self.covariates, self.use_loco, self.maf, self.first_run, self.output_files, geno_file=self.temp_bimbam_genofile)
            results = marker_obs
        elif self.mapping_method == "rqtl_plink":
            results = self.run_rqtl_plink()
        elif self.mapping_method == "rqtl_geno" or self.mapping_method == "rqtl2_geno":
            self.perm_strata = []
            if "perm_strata" in start_vars and "categorical_vars" in start_vars:
                self.categorical_vars = start_vars["categorical_vars"].split(
                    ",")
                if len(self.categorical_vars) and start_vars["perm_strata"] == "True":
                    primary_samples = SampleList(dataset=self.dataset,
                                                 sample_names=self.samples,
                                                 this_trait=self.this_trait)

                    self.perm_strata = get_perm_strata(
                        self.this_trait, primary_samples, self.categorical_vars, self.samples)
            self.score_type = "-logP"
            self.control_marker = start_vars['control_marker']
            self.do_control = start_vars['do_control']
            if 'mapmethod_rqtl' in start_vars:
                self.method = start_vars['mapmethod_rqtl']
            else:
                self.method = "em"
            self.model = start_vars['mapmodel_rqtl']
            self.cross_type = self.dataset.group.get_type()
            self.pair_scan = False
            if start_vars['pair_scan'] == "true":
               self.pair_scan = True
            self.use_rqtl2 = False
            if self.mapping_method  == "rqtl2_geno":
                self.use_rqtl2 = True
            if self.permCheck and self.num_perm > 0:
                self.perm_output, self.suggestive, self.significant, results = rqtl_mapping.run_rqtl(
                    self.this_trait.name, self.vals, self.samples, self.dataset, self.pair_scan, self.mapping_scale, self.model, self.method, self.num_perm, self.perm_strata, self.do_control, self.control_marker, self.manhattan_plot, self.covariates, run_id=self.run_id, use_rqtl2 = self.use_rqtl2, geno_file=self.temp_genofile)
            else:
                results = rqtl_mapping.run_rqtl(self.this_trait.name, self.vals, self.samples, self.dataset, self.pair_scan, self.mapping_scale, self.model, self.method,
                                                     self.num_perm, self.perm_strata, self.do_control, self.control_marker, self.manhattan_plot,
                                                self.covariates, run_id=self.run_id, use_rqtl2 =self.use_rqtl2, geno_file=self.temp_genofile)
        elif self.mapping_method == "reaper":
            if "startMb" in start_vars:  # ZS: Check if first time page loaded, so it can default to ON
                if "additiveCheck" in start_vars:
                    self.additiveCheck = start_vars['additiveCheck']
                else:
                    self.additiveCheck = False

                if "bootCheck" in start_vars:
                    self.bootCheck = "ON"
                else:
                    self.bootCheck = False
                self.num_bootstrap = int(start_vars['num_bootstrap'])
            else:
                self.additiveCheck = "ON"
                try:
                    if int(start_vars['num_bootstrap']) > 0:
                        self.bootCheck = "ON"
                        self.num_bootstrap = int(start_vars['num_bootstrap'])
                    else:
                        self.bootCheck = False
                        self.num_bootstrap = 0
                except:
                    self.bootCheck = False
                    self.num_bootstrap = 0

            self.control_marker = start_vars['control_marker']
            self.do_control = start_vars['do_control']

            self.first_run = True
            self.output_files = None
            # ZS: check if first run so existing result files can be used if it isn't (for example zooming on a chromosome, etc)
            if 'first_run' in start_vars:
                self.first_run = False
                if 'output_files' in start_vars:
                    self.output_files = start_vars['output_files'].split(
                        ",")

            results, self.perm_output, self.suggestive, self.significant, self.bootstrap_results, self.output_files = qtlreaper_mapping.run_reaper(self.this_trait,
                                                                                                                                                    self.dataset,
                                                                                                                                                    self.samples,
                                                                                                                                                    self.vals,
                                                                                                                                                    self.json_data,
                                                                                                                                                    self.num_perm,
                                                                                                                                                    self.bootCheck,
                                                                                                                                                    self.num_bootstrap,
                                                                                                                                                    self.do_control,
                                                                                                                                                    self.control_marker,
                                                                                                                                                    self.manhattan_plot,
                                                                                                                                                    self.first_run,
                                                                                                                                                    self.output_files,
                                                                                                                                                    geno_file=self.temp_genofile)
        elif self.mapping_method == "plink":
            self.score_type = "-logP"
            self.manhattan_plot = True
            results = plink_mapping.run_plink(
                self.this_trait, self.dataset, self.species, self.vals, self.maf)
            #results = self.run_plink()

        self.no_results = False
        self.results_detail = None
        if len(results) == 0:
            self.no_results = True
            self.results_detail = describe_output(self.output_files)
        else:
            if self.pair_scan == True:
                self.figure_data = results[0]
                self.table_data = results[1]
                # pair scans link from the figure rather than the results
                # table, so they keep the single-marker check
                self.geno_db_exists = geno_db_exists(
                    self.dataset, [self.figure_data])
            else:
                # Check the genotypes are databased, so the marker/additive
                # links that read them from the DB are only rendered when they
                # will work. Only the markers in the results table are linked,
                # so those are the ones checked (the full run can be millions
                # of markers). See geno_db_exists.
                self.trimmed_markers = trim_markers_for_table(results)
                self.geno_db_exists = geno_db_exists(
                    self.dataset, self.trimmed_markers)
                self.qtl_results = []
                self.results_for_browser = []
                self.annotations_for_browser = []
                # Whichever of Mb/cM this run is plotted on (see
                # genetic_scale_coord). Used below for the position each marker
                # displays, so the table cannot disagree with the figure and the
                # results export about what the numbers mean.
                plot_coord = genetic_scale_coord(self.mapping_scale, results)
                # reaper reports one bootstrap count per marker, in the same
                # order as the markers (see parse_reaper_output). Carry the
                # count on the marker it belongs to rather than relying on that
                # order downstream: the figure and the original PIL figure both
                # draw the counts, and an index-based pairing breaks as soon as
                # anything filters or thins the marker list.
                boot_counts = self.bootstrap_results or []
                highest_chr = 1  # This is needed in order to convert the highest chr to X/Y
                for marker_index, marker in enumerate(results):
                    marker['hmac'] = hmac.data_hmac('{}:{}'.format(marker['name'], self.dataset.group.name + "Geno"))
                    if 'Mb' in marker:
                        this_ps = marker['Mb'] * 1000000
                    else:
                        this_ps = marker['cM'] * 1000000

                    browser_marker = dict(
                        chr=str(marker['chr']),
                        rs=marker['name'],
                        ps=this_ps,
                        url="/show_trait?trait_id=" + \
                            marker['name'] + "&dataset=" + \
                        self.dataset.group.name + "Geno"
                    )

                    if self.geno_db_exists == "True":
                        annot_marker = dict(
                            name=str(marker['name']),
                            chr=str(marker['chr']),
                            rs=marker['name'],
                            pos=this_ps,
                            url="/show_trait?trait_id=" + \
                                marker['name'] + "&dataset=" + \
                            self.dataset.group.name + "Geno"
                        )
                    else:
                        annot_marker = dict(
                            name=str(marker['name']),
                            chr=str(marker['chr']),
                            rs=marker['name'],
                            pos=this_ps
                        )

                    if 'lrs_value' in marker and marker['lrs_value'] > 0:
                        browser_marker['p_wald'] = 10**- \
                            (marker['lrs_value'] / 4.61)
                    elif 'lod_score' in marker and marker['lod_score'] > 0:
                        browser_marker['p_wald'] = 10**-(marker['lod_score'])
                    else:
                        browser_marker['p_wald'] = 0

                    self.results_for_browser.append(browser_marker)
                    self.annotations_for_browser.append(annot_marker)
                    if str(marker['chr']) > '0' or str(marker['chr']) == "X" or str(marker['chr']) == "X/Y":
                        if str(marker['chr']) > str(highest_chr) or str(marker['chr']) == "X" or str(marker['chr']) == "X/Y":
                            highest_chr = marker['chr']
                        if ('lod_score' in marker.keys()) or ('lrs_value' in marker.keys()):
                            # The position shown is on the scale the figure and
                            # the results export use (see genetic_scale_coord),
                            # not whichever of Mb/cM the marker happens to
                            # carry. reaper emits both, so always preferring Mb
                            # displayed a genetic-scale run's positions in Mb
                            # while the table heading still said cM.
                            if plot_coord == 'cM' and 'cM' in marker.keys():
                                marker['display_pos'] = "Chr" + \
                                    str(marker['chr']) + ": " + \
                                    "{:.3f}".format(marker['cM'])
                            elif 'Mb' in marker.keys():
                                marker['display_pos'] = "Chr" + \
                                    str(marker['chr']) + ": " + \
                                    "{:.6f}".format(marker['Mb'])
                            elif 'cM' in marker.keys():
                                marker['display_pos'] = "Chr" + \
                                    str(marker['chr']) + ": " + \
                                    "{:.3f}".format(marker['cM'])
                            else:
                                marker['display_pos'] = "N/A"
                            if marker_index < len(boot_counts):
                                marker['boot_count'] = boot_counts[marker_index]
                            self.qtl_results.append(marker)

                total_markers = len(self.qtl_results)
                export_mapping_results(self.dataset, self.this_trait, self.qtl_results, self.mapping_results_path,
                                       self.mapping_method, self.mapping_scale, self.score_type,
                                       self.transform, self.covariates, self.n_samples, self.vals_hash)

                # Only the methods that run against the very large genotype
                # files - in practice GEMMA - need their markers thinned out
                # for the figure. A reaper run's results are already small
                # enough to send whole, and thinning them would additionally
                # break the pairing between a marker and its bootstrap count,
                # which is matched up by position rather than carried on the
                # marker.
                if (len(self.qtl_results) > 30000
                        and self.mapping_method != "reaper"):
                    self.qtl_results = trim_markers_for_figure(
                        self.qtl_results)
                    self.results_for_browser = trim_markers_for_figure(
                        self.results_for_browser)
                    filtered_annotations = []
                    for marker in self.results_for_browser:
                        for annot_marker in self.annotations_for_browser:
                            if annot_marker['rs'] == marker['rs']:
                                filtered_annotations.append(annot_marker)
                                break
                    self.annotations_for_browser = filtered_annotations
                    browser_files = write_input_for_browser(
                        self.dataset, self.results_for_browser, self.annotations_for_browser)
                else:
                    browser_files = write_input_for_browser(
                        self.dataset, self.results_for_browser, self.annotations_for_browser)

                chr_lengths = get_chr_lengths(
                    self.mapping_scale, self.mapping_method, self.dataset, self.qtl_results)
                # Whether those lengths (and so the plotted positions) are in
                # cM. Passed to the client so the figure reads the decision
                # instead of re-deriving it from the mapping method.
                chr_lengths_in_cm = (
                    genetic_scale_coord(self.mapping_scale, self.qtl_results)
                    == "cM")

                # ZS: For zooming into genome browser, need to pass chromosome name instead of number
                if self.dataset.group.species == "mouse":
                    if self.selected_chr == 20:
                        this_chr = "X"
                    else:
                        this_chr = str(self.selected_chr)
                elif self.dataset.group.species == "rat":
                    if self.selected_chr == 21:
                        this_chr = "X"
                    else:
                        this_chr = str(self.selected_chr)
                else:
                    if self.selected_chr == 22:
                        this_chr = "X"
                    elif self.selected_chr == 23:
                        this_chr = "Y"
                    else:
                        this_chr = str(self.selected_chr)

                if self.mapping_method != "gemma":
                    if self.score_type == "LRS":
                        significant_for_browser = self.significant / 4.61
                    else:
                        significant_for_browser = self.significant

                    self.js_data = dict(
                        #result_score_type = self.score_type,
                        #this_trait = self.this_trait.name,
                        #data_set = self.dataset.name,
                        #maf = self.maf,
                        #manhattan_plot = self.manhattan_plot,
                        #mapping_scale = self.mapping_scale,
                        #chromosomes = chromosome_mb_lengths,
                        #qtl_results = self.qtl_results,
                        categorical_vars=self.categorical_vars,
                        chr_lengths=chr_lengths,
                        chr_lengths_in_cm=chr_lengths_in_cm,
                        num_perm=self.num_perm,
                        perm_results=self.perm_output,
                        significant=significant_for_browser,
                        browser_files=browser_files,
                        selected_chr=this_chr,
                        total_markers=total_markers
                    )
                else:
                    self.js_data = dict(
                        chr_lengths=chr_lengths,
                        chr_lengths_in_cm=chr_lengths_in_cm,
                        browser_files=browser_files,
                        selected_chr=this_chr,
                        total_markers=total_markers
                    )

    def run_rqtl_plink(self):
        # os.chdir("") never do this inside a webserver!!

        output_filename = webqtlUtil.genRandStr("%s_%s_" % (
            self.dataset.group.name, self.this_trait.name))

        plink_mapping.gen_pheno_txt_file_plink(
            self.this_trait, self.dataset, self.vals, pheno_filename=output_filename)

        rqtl_command = './plink --noweb --ped %s.ped --no-fid --no-parents --no-sex --no-pheno --map %s.map --pheno %s/%s.txt --pheno-name %s --maf %s --missing-phenotype -9999 --out %s%s --assoc ' % (
            self.dataset.group.name, self.dataset.group.name, TMPDIR, plink_output_filename, self.this_trait.name, self.maf, TMPDIR, plink_output_filename)

        os.system(rqtl_command)

        count, p_values = self.parse_rqtl_output(plink_output_filename)

    def identify_empty_samples(self):
        no_val_samples = []
        for sample_count, val in enumerate(self.vals):
            if val == "x":
                no_val_samples.append(sample_count)
        return no_val_samples

    def trim_genotypes(self, genotype_data, no_value_samples):
        trimmed_genotype_data = []
        for marker in genotype_data:
            new_genotypes = []
            for item_count, genotype in enumerate(marker):
                if item_count in no_value_samples:
                    continue
                try:
                    genotype = float(genotype)
                except ValueError:
                    genotype = np.nan
                    pass
                new_genotypes.append(genotype)
            trimmed_genotype_data.append(new_genotypes)
        return trimmed_genotype_data


def export_mapping_results(dataset, trait, markers, results_path, mapping_method, mapping_scale, score_type, transform, covariates, n_samples, vals_hash):
    if mapping_scale == "physic":
        scale_string = "Mb"
    else:
        scale_string = "cM"
    with open(results_path, "w+") as output_file:
        output_file.write(
            "Time/Date: " + datetime.datetime.now().strftime("%x / %X") + "\n")
        output_file.write(
            "Population: " + dataset.group.species.title() + " " + dataset.group.name + "\n")
        output_file.write("Data Set: " + dataset.fullname + "\n")
        output_file.write("Trait: " + trait.display_name + "\n")
        output_file.write("Trait Hash: " + vals_hash + "\n")
        output_file.write("N Samples: " + str(n_samples) + "\n")
        output_file.write("Mapping Tool: " + str(mapping_method) + "\n")
        if len(transform) > 0:
            transform_text = "Transform - "
            if transform == "qnorm":
                transform_text += "Quantile Normalized"
            elif transform == "log2" or transform == "log10":
                transform_text += transform.capitalize()
            elif transform == "sqrt":
                transform_text += "Square Root"
            elif transform == "zscore":
                transform_text += "Z-Score"
            elif transform == "invert":
                transform_text += "Invert +/-"
            else:
                transform_text = ""
            output_file.write(transform_text + "\n")
        if dataset.type == "ProbeSet":
            if trait.symbol:
                output_file.write("Gene Symbol: " + trait.symbol + "\n")
            output_file.write("Location: " + str(trait.chr) + \
                              " @ " + str(trait.mb) + " Mb\n")
        if len(covariates) > 0:
            output_file.write("Cofactors (dataset - trait):\n")
            for covariate in covariates.split(","):
                trait_name = covariate.split(":")[0]
                dataset_name = covariate.split(":")[1]
                output_file.write(dataset_name + " - " + trait_name + "\n")
        output_file.write("\n")
        output_file.write("Name,Chr,")
        if score_type.lower() == "-logP":
            score_type = "-logP"
        output_file.write(scale_string + "," + score_type)
        if "additive" in list(markers[0].keys()):
            output_file.write(",Additive")
        if "dominance" in list(markers[0].keys()):
            output_file.write(",Dominance")
        output_file.write("\n")
        for i, marker in enumerate(markers):
            output_file.write(marker['name'] + "," + str(marker['chr']) + ",")
            output_file.write(str(marker[scale_string]) + ",")
            if score_type == "-logP":
                output_file.write(str(marker['lod_score']))
            else:
                output_file.write(str(marker['lrs_value']))
            if "additive" in list(marker.keys()):
                output_file.write("," + str(marker['additive']))
            if "dominance" in list(marker.keys()):
                output_file.write("," + str(marker['dominance']))
            if i < (len(markers) - 1):
                output_file.write("\n")


def trim_markers_for_figure(markers):
    if 'p_wald' in list(markers[0].keys()):
        score_type = 'p_wald'
    elif 'lod_score' in list(markers[0].keys()):
        score_type = 'lod_score'
    else:
        score_type = 'lrs_value'

    filtered_markers = []
    low_counter = 0
    med_counter = 0
    high_counter = 0
    for marker in markers:
        if score_type == 'p_wald':
            if marker[score_type] > 0.1:
                if low_counter % 20 == 0:
                    filtered_markers.append(marker)
                low_counter += 1
            elif 0.1 >= marker[score_type] > 0.01:
                if med_counter % 10 == 0:
                    filtered_markers.append(marker)
                med_counter += 1
            elif 0.01 >= marker[score_type] > 0.001:
                if high_counter % 2 == 0:
                    filtered_markers.append(marker)
                high_counter += 1
            else:
                filtered_markers.append(marker)
        elif score_type == 'lod_score':
            if marker[score_type] < 1:
                if low_counter % 20 == 0:
                    filtered_markers.append(marker)
                low_counter += 1
            elif 1 <= marker[score_type] < 2:
                if med_counter % 10 == 0:
                    filtered_markers.append(marker)
                med_counter += 1
            elif 2 <= marker[score_type] <= 3:
                if high_counter % 2 == 0:
                    filtered_markers.append(marker)
                high_counter += 1
            else:
                filtered_markers.append(marker)
        else:
            if marker[score_type] < 4.61:
                if low_counter % 20 == 0:
                    filtered_markers.append(marker)
                low_counter += 1
            elif 4.61 <= marker[score_type] < (2 * 4.61):
                if med_counter % 10 == 0:
                    filtered_markers.append(marker)
                med_counter += 1
            elif (2 * 4.61) <= marker[score_type] <= (3 * 4.61):
                if high_counter % 2 == 0:
                    filtered_markers.append(marker)
                high_counter += 1
            else:
                filtered_markers.append(marker)
    return filtered_markers


def trim_markers_for_table(markers):
    if 'lod_score' in list(markers[0].keys()):
        sorted_markers = sorted(
            markers, key=lambda k: k['lod_score'], reverse=True)
    else:
        sorted_markers = sorted(
            markers, key=lambda k: k['lrs_value'], reverse=True)

    #ZS: So we end up with a list of just 2000 markers
    if len(sorted_markers) >= 25000:
        trimmed_sorted_markers = sorted_markers[:25000]
        return trimmed_sorted_markers
    else:
        return sorted_markers


def write_input_for_browser(this_dataset, gwas_results, annotations):
    file_base = this_dataset.group.name + "_" + \
        ''.join(random.choice(string.ascii_uppercase + string.digits)
                for _ in range(6))
    gwas_filename = file_base + "_GWAS"
    annot_filename = file_base + "_ANNOT"
    gwas_path = "{}/gn2/".format(TEMPDIR) + gwas_filename
    annot_path = "{}/gn2/".format(TEMPDIR) + annot_filename

    with open(gwas_path + ".json", "w") as gwas_file, open(annot_path + ".json", "w") as annot_file:
        gwas_file.write(json.dumps(gwas_results))
        annot_file.write(json.dumps(annotations))

    return [gwas_filename, annot_filename]


def _missing_percent(missing, total):
    """`missing` as a percentage of `total`, rounded up to one decimal.

    Rounded up so a ratio just over the tolerance cannot print as exactly the
    tolerance, which reads like a contradiction next to "over the 20%
    tolerance" when it comes from 5001 of 25000 markers.
    """
    return ((missing * 1000 + total - 1) // total) / 10.0


def geno_db_exists(this_dataset, markers):
    """Whether the genotypes for `markers` are in the database.

    The marker and additive-effect links in the results table are built from
    the *databased* genotypes, so a marker that is in the genotype file used
    for mapping but not in the database produces a link that errors out
    (CorrScatterPlot ends up doing linregress on no data).

    The links are only hidden when more than GENO_DB_MISSING_TOLERANCE_PERCENT
    of the linked markers cannot be resolved: one or two markers out of sync -
    every BXD-derived group currently has exactly one in its .geno file that
    never reached the database - should not cost the whole table its links,
    while a genuinely stale database leaves most of them dangling. The
    tolerance is a trade-off rather than a guarantee: a partly-linked table
    gives no way to tell which rows are trustworthy, and a marker being
    databased says nothing about its databased *values* matching the file
    either.

    Only the markers that are actually linked are checked - the trimmed results
    table, which `trim_markers_for_table` caps - because a dense SNP run has
    millions of markers and scanning them all would not be worth the cost.
    Names are counted in batches of GENO_DB_CHECK_BATCH, and the scan stops as
    soon as the tolerance is exceeded.

    Two things are checked:
    - a genotypes dataset/freeze exists for this group
    - each of those markers is in that freeze, with data. Resolved through
      GenoXRef rather than Geno.Name alone (Geno rows are shared between
      freezes and species, so a bare name match can hit another freeze's row),
      and requiring a GenoData row because a marker whose every strain value
      was blank/unmapped is still written to GenoXRef while getting no data at
      all - it would fail the same way.

    Returns "True"/"False" as a string: the value is cached with the run's
    inputs and the templates compare it against "True".

    A database error is treated as "not databased" (links off) rather than
    failing the whole mapping, which is what this function has always done.
    """
    names = set()
    for marker in markers or ():
        name = (marker.get("name") if isinstance(marker, dict)
                else getattr(marker, "name", None))
        if name:
            names.add(str(name))
    if not names:
        return "False"

    try:
        with database_connection(get_setting("SQL_URI")) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT Id FROM GenoFreeze WHERE Name = %s",
                    (this_dataset.group.name + "Geno",))
                freeze = cursor.fetchone()
                if not freeze:
                    return "False"
                freeze_id = freeze[0]

                ordered = sorted(names)
                total = len(ordered)
                missing = 0
                for start in range(0, total, GENO_DB_CHECK_BATCH):
                    batch = ordered[start:start + GENO_DB_CHECK_BATCH]
                    cursor.execute(
                        "SELECT COUNT(DISTINCT Geno.Name) FROM Geno, GenoXRef "
                        "WHERE GenoXRef.GenoId = Geno.Id "
                        "AND GenoXRef.GenoFreezeId = %s "
                        "AND Geno.Name IN (" +
                        ", ".join(["%s"] * len(batch)) + ") "
                        "AND EXISTS (SELECT 1 FROM GenoData "
                        "WHERE GenoData.Id = GenoXRef.DataId)",
                        (freeze_id, *batch))
                    missing += len(batch) - cursor.fetchone()[0]
                    if (missing * 100
                            > total * GENO_DB_MISSING_TOLERANCE_PERCENT):
                        logger.info(
                            "%sGeno: %d of %d linked markers (%.1f%%) are "
                            "missing from the database, over the %d%% "
                            "tolerance; hiding the marker links",
                            this_dataset.group.name, missing, total,
                            _missing_percent(missing, total),
                            GENO_DB_MISSING_TOLERANCE_PERCENT)
                        return "False"
                if missing:
                    logger.info(
                        "%sGeno: %d of %d linked markers (%.1f%%) are missing "
                        "from the database, within the %d%% tolerance; keeping "
                        "the marker links",
                        this_dataset.group.name, missing, total,
                        _missing_percent(missing, total),
                        GENO_DB_MISSING_TOLERANCE_PERCENT)
    except Exception:
        logger.exception(
            "Could not check the genotype database for %sGeno; "
            "hiding the marker links", this_dataset.group.name)
        return "False"
    return "True"


def genetic_scale_coord(mapping_scale, qtl_results):
    """Which marker field holds the plotted position for these results.

    Returns None on a physical scale. On a genetic scale a run is plotted on
    the genetic map, so cM is the coordinate of record: that is what the
    results export (export_mapping_results), the results table header and the
    original figure all already use. Results that only carry physical
    positions - gemma never emits cM - keep using Mb, so this follows the data
    rather than the method name.

    The caller and the client both derive the coordinate from this one
    function, so the plotted positions cannot disagree with the chromosome
    lengths they are drawn against.
    """
    if mapping_scale == "physic":
        return None
    if qtl_results and 'cM' in qtl_results[0]:
        return 'cM'
    return 'Mb'


def get_chr_lengths(mapping_scale, mapping_method, dataset, qtl_results):
    # mapping_method is kept for callers, but the coordinate now follows the
    # results themselves (see genetic_scale_coord) rather than the method name.
    chr_lengths = []
    if mapping_scale == "physic":
        with database_connection(get_setting("SQL_URI")) as conn, conn.cursor() as db_cursor:
            for i, the_chr in enumerate(dataset.species.chromosomes.chromosomes(db_cursor)):
                this_chr = {
                    "chr": dataset.species.chromosomes.chromosomes(db_cursor)[the_chr].name,
                    "size": str(dataset.species.chromosomes.chromosomes(db_cursor)[the_chr].length)
                }
                chr_lengths.append(this_chr)
    else:
        coord = genetic_scale_coord(mapping_scale, qtl_results)
        # A genetic map runs along each chromosome, so a chromosome's length is
        # the span its own markers cover, and each marker is plotted at its
        # distance from the first marker of that chromosome. That is what the
        # original figure does: display_mapping_results builds ChrLengthCMList
        # from _chr[-1].cM - _chr[0].cM and draws loci at cM - first cM.
        # Mb is already measured from the start of its chromosome, so its
        # positions are left alone and it only needs the span.
        relative_to_first = coord == "cM"

        # Group the markers by the chromosome name they carry, keeping that
        # name as it is. Coercing the names to integers (and folding every
        # symbolic name, such as X, into "20") produced lengths that the
        # markers could not be matched against - the figure looks a marker's
        # chromosome up by name - so those chromosomes silently disappeared.
        spans = {}
        for result in qtl_results:
            chr_name = str(result['chr'])
            position = float(result[coord])
            if chr_name in spans:
                lowest_pos, highest_pos = spans[chr_name]
                spans[chr_name] = (min(lowest_pos, position),
                                   max(highest_pos, position))
            else:
                spans[chr_name] = (position, position)

        # Numeric chromosomes first, in order, then the symbolic ones: the
        # figure and the chromosome selector both assume this order.
        def sort_key(chr_name):
            try:
                return (0, int(chr_name), "")
            except ValueError:
                return (1, 0, chr_name)

        for chr_name in sorted(spans, key=sort_key):
            lowest_pos, highest_pos = spans[chr_name]
            chr_lengths.append(chromosome_length(
                chr_name, lowest_pos, highest_pos, relative_to_first))

    return chr_lengths


def chromosome_length(chr_name, lowest_pos, highest_pos, relative_to_first):
    """One chr_lengths entry: how much of the mapped coordinate a chromosome covers.

    Markers are drawn inside their chromosome's band, so an entry may also
    carry the position its band has to start at ("start") when the coordinate is
    not already relative to the chromosome. cM is the case that needs it: a
    genetic map is numbered from the start of the first chromosome, so without
    the offset every chromosome's markers would be drawn at their genome-wide
    distance from chromosome 1.
    """
    if lowest_pos is None or highest_pos is None:
        return {"chr": str(chr_name), "size": "0"}

    length = {
        "chr": str(chr_name),
        "size": str((highest_pos - lowest_pos if relative_to_first else highest_pos) * 1000000),
    }
    if relative_to_first:
        length["start"] = str(lowest_pos * 1000000)
    return length


def get_genofile_samplelist(dataset):
    genofile_samplelist = []

    genofile_json = dataset.group.get_genofiles()
    for genofile in genofile_json:
        if genofile['location'] == dataset.group.genofile and 'sample_list' in genofile:
            genofile_samplelist = genofile['sample_list']

    return genofile_samplelist


def generate_geno_file_with_parents_f1(dataset):
    """Generate a temporary .geno file with parental and F1 strains appended.

    Mapping tools that read a group's .geno file directly will ignore any
    samples that aren't present in that file. Since the parental and F1
    strains aren't included in the .geno file, this generates a temporary copy
    with those strains appended (using their inferred genotypes) so they can be
    mapped.

    Returns the absolute path to the generated file, or None if the group has
    no parental/F1 strains.
    """
    group = dataset.group
    if not (group.parlist or group.f1list):
        return None

    source_name = group.genofile or (group.name + ".geno")
    source_path = locate(source_name, "genotype")

    with open(source_path, "r") as geno_file:
        lines = geno_file.readlines()

    mat_code = pat_code = "U"
    het_code = "H"
    for line in lines:
        if line.startswith("@mat:"):
            mat_code = line.split(":")[1].strip()
        elif line.startswith("@pat:"):
            pat_code = line.split(":")[1].strip()
        elif line.startswith("@het:"):
            het_code = line.split(":")[1].strip()

    # New columns, ordered to match all_samples_ordered() (parents then F1s)
    inferred_columns = []
    if group.parlist and len(group.parlist) >= 2:
        inferred_columns.append((group.parlist[0], mat_code))
        inferred_columns.append((group.parlist[1], pat_code))
    if group.f1list:
        for f1_name in group.f1list:
            inferred_columns.append((f1_name, het_code))

    if not inferred_columns:
        return None

    new_sample_names = [name for name, _ in inferred_columns]
    new_genotypes = [code for _, code in inferred_columns]

    output_path = os.path.join(
        TEMPDIR,
        "{}_incparentsf1_{}.geno".format(group.name, uuid.uuid4().hex[:8]))

    with open(output_path, "w") as out_file:
        for line in lines:
            if line.startswith("Chr"):
                out_file.write(
                    line.rstrip("\n") + "\t" + "\t".join(new_sample_names) + "\n")
            elif not line.strip() or line[0] in "#@":
                out_file.write(line)
            else:
                out_file.write(
                    line.rstrip("\n") + "\t" + "\t".join(new_genotypes) + "\n")

    return output_path


def generate_bimbam_geno_with_parents_f1(dataset):
    """Generate a temporary BIMBAM _geno.txt file with parent/F1 columns prepended.

    GEMMA reads BIMBAM files (rather than .geno) and its phenotype file is
    positional (no sample names), so both the genotype columns and the phenotype
    values must have parents/F1s in matching order. The BIMBAM encoding is
    maternal allele = 1, paternal allele = 0, heterozygote = 0.5.

    Returns the absolute path to the generated file, or None if the group has no
    parental/F1 strains or no BIMBAM file.
    """
    group = dataset.group
    if not (group.parlist or group.f1list):
        return None

    genofile_name = (group.genofile or (group.name + ".geno"))[:-5]
    source_path = locate_ignore_error(
        f"{genofile_name}_geno.txt", "genotype/bimbam")
    if not source_path:
        return None

    # New columns, ordered to match the mapping sample list (parents then F1s)
    inferred = []
    if group.parlist and len(group.parlist) >= 2:
        inferred.append(" 1")    # maternal allele
        inferred.append(" 0")    # paternal allele
    if group.f1list:
        for _ in group.f1list:
            inferred.append(" 0.5")

    if not inferred:
        return None

    output_path = os.path.join(
        TEMPDIR,
        "{}_incparentsf1_{}_geno.txt".format(group.name, uuid.uuid4().hex[:8]))

    with open(source_path, "r") as src, open(output_path, "w") as out_file:
        for line in src:
            line = line.rstrip("\n")
            parts = line.split(",")
            # parts[0] = marker id, parts[1] = " X", parts[2] = " Y",
            # parts[3:] = genotypes
            out_file.write(",".join(parts[:3] + inferred + parts[3:]) + "\n")

    return output_path


def get_perm_strata(this_trait, sample_list, categorical_vars, used_samples):
    perm_strata_strings = []
    for sample in used_samples:
        if sample in list(sample_list.sample_attribute_values.keys()):
            combined_string = ""
            for var in categorical_vars:
                if var in sample_list.sample_attribute_values[sample]:
                    combined_string += str(
                        sample_list.sample_attribute_values[sample][var])
                else:
                    combined_string += "NA"
        else:
            combined_string = "NA"

        perm_strata_strings.append(combined_string)

    d = dict([(y, x + 1)
              for x, y in enumerate(sorted(set(perm_strata_strings)))])
    list_to_numbers = [d[x] for x in perm_strata_strings]
    perm_strata = list_to_numbers

    return perm_strata
