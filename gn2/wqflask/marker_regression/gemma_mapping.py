# Copyright (C) 2015-2023, 2025-2026 Zachary A. Sloan
# Copyright (C) 2016, 2018 Pjotr Prins
# Copyright (C) 2020 Alexander Kabui
# Copyright (C) 2020-2022 Bonface Munyoki
# Copyright (C) 2022-2025 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac

import os
import subprocess
import re
import tempfile
import math
import string
import random
import json
import logging

from gn2.base import webqtlConfig
from gn2.base.trait import create_trait
from gn2.base.data_set import create_dataset
from gn2.utility.redis_tools import get_redis_conn
from gn2.utility.tools import flat_files, assert_file
from gn2.utility.tools import GEMMA_WRAPPER_COMMAND
from gn2.utility.tools import TEMPDIR
from gn2.utility.tools import WEBSERVER_MODE
from gn2.utility.tools import get_setting
from gn_libs.mysqldb import database_connection
from gn3.computations.gemma import generate_hash_of_string

from gn2.wqflask.marker_regression.rqtl_mapping import RQTLError


GEMMAOPTS = "-debug"
if WEBSERVER_MODE == 'PROD':
    GEMMAOPTS = "-no-check"


def run_gemma_wrapper(command, output_file=None):
    """Run one gemma-wrapper command and hand back what it said.

    os.system() threw the wrapper's output at the server log and returned a
    status nobody looked at, so when the wrapper could not run at all -- for
    instance "parallel: command not found (looked in PATH)" -- the mapping
    simply had no results and the page said only that.  The output now comes
    back here so the error page can show it.
    """
    logging.debug("gemma-wrapper: %s", command)
    completed = subprocess.run(
        command, shell=True, capture_output=True, text=True, check=False)
    output = f"{completed.stdout or ''}{completed.stderr or ''}".strip()
    if output:
        logging.info("gemma-wrapper output: %s", output)
    # Keep the words, drop Ruby's backtrace: "/gnu/store/...:812:in `block'"
    # tells the person reading the page nothing, while "gemma: **** WARNING ..."
    # and "FATAL ERROR: ..." are the whole point.
    summary = "\n".join(
        line for line in output.splitlines()
        if not line.lstrip().startswith("from ")
        and not re.match(r"^\S*/gnu/store/\S*:\d+:in ", line))
    if completed.returncode != 0:
        raise RQTLError(
            (f"The GEMMA wrapper failed (exit status {completed.returncode}): "
             f"{summary[-1200:] or 'it printed nothing'}"),
            503)
    if output_file and (not os.path.exists(output_file)
                        or os.path.getsize(output_file) == 0):
        raise RQTLError(
            (f"The GEMMA wrapper ran but wrote no results to {output_file}. "
             f"Its output was: {summary[-1200:] or 'nothing'}"),
            503)
    return output


def generate_random_n_string(n):
    return ''.join(random.choice(string.ascii_uppercase + string.digits)
                   for _ in range(n))


def run_gemma(this_trait, this_dataset, samples, vals, covariates, use_loco,
              maf=0.01, first_run=True, output_files=None, geno_file=None):
    """Generates p-values for each marker using GEMMA"""

    if this_dataset.group.genofile is not None:
        genofile_name = this_dataset.group.genofile[:-5]
    else:
        genofile_name = this_dataset.group.name

    if geno_file is not None:
        bimbam_geno_filepath = geno_file
    else:
        bimbam_geno_filepath = f"{flat_files('genotype/bimbam')}/{genofile_name}_geno.txt"

    if first_run:
        pheno_filename = gen_pheno_txt_file(this_dataset, genofile_name, vals)

        if not os.path.isfile(f"{webqtlConfig.GENERATED_IMAGE_DIR}"
                              f"{genofile_name}_output.assoc.txt"):
            open((f"{webqtlConfig.GENERATED_IMAGE_DIR}"
                  f"{genofile_name}_output.assoc.txt"),
                 "w+")

        k_output_filename = (f"{this_dataset.group.name}_K_"
                             f"{generate_random_n_string(6)}")
        gwa_output_filename = (f"{this_dataset.group.name}_GWA_"
                               f"{generate_random_n_string(6)}")


        this_chromosomes_name = []
        with database_connection(get_setting("SQL_URI")) as conn, conn.cursor() as db_cursor:
            for this_chr in this_dataset.species.chromosomes.chromosomes(db_cursor):
                this_chromosomes_name.append(this_dataset.species.chromosomes.chromosomes(db_cursor)[this_chr].name)

        chr_list_string = ",".join(this_chromosomes_name)
        if covariates != "":
            covar_filename = gen_covariates_file(this_dataset, covariates, samples)
        if str(use_loco).lower() == "true":
            bimbam_dir = flat_files('genotype/bimbam')
            geno_filepath = assert_file(bimbam_geno_filepath)
            pheno_filepath = f"{TEMPDIR}/gn2/{pheno_filename}.txt"
            snps_filepath = assert_file(
                f"{bimbam_dir}/{genofile_name}_snps.txt")
            k_json_output_filepath = f"{TEMPDIR}/gn2/{k_output_filename}.json"
            generate_k_command = (f"{GEMMA_WRAPPER_COMMAND} --json --loco "
                                  f"{chr_list_string} -- {GEMMAOPTS} "
                                  f"-g {geno_filepath} -p "
                                  f"{pheno_filepath} -a "
                                  f"{snps_filepath} -gk > "
                                  f"{k_json_output_filepath}")
            run_gemma_wrapper(generate_k_command, k_json_output_filepath)

            gemma_command = (f"{GEMMA_WRAPPER_COMMAND} --json --loco "
                             f"--input {k_json_output_filepath} "
                             f"-- {GEMMAOPTS} "
                             f"-g {geno_filepath} "
                             f"-p {pheno_filepath} ")
            if covariates != "":
                gemma_command += (f"-c {TEMPDIR}/gn2/"
                                  f"{covar_filename}.txt "
                                  f"-a {flat_files('genotype/bimbam')}/"
                                  f"{genofile_name}_snps.txt "
                                  f"-lmm 9 -maf {maf} > {TEMPDIR}/gn2/"
                                  f"{gwa_output_filename}.json")
            else:
                gemma_command += (f"-a {flat_files('genotype/bimbam')}/"
                                  f"{genofile_name}_snps.txt -lmm 9 -maf "
                                  f"{maf} > "
                                  f"{TEMPDIR}/gn2/{gwa_output_filename}.json")

        else:
            generate_k_command = (f"{GEMMA_WRAPPER_COMMAND} --json -- "
                                  f"{GEMMAOPTS} "
                                  f" -g {bimbam_geno_filepath} -p "
                                  f"{TEMPDIR}/gn2/{pheno_filename}.txt -a "
                                  f"{flat_files('genotype/bimbam')}/"
                                  f"{genofile_name}_snps.txt -gk > "
                                  f"{TEMPDIR}/gn2/{k_output_filename}.json")
            run_gemma_wrapper(
                generate_k_command,
                f"{TEMPDIR}/gn2/{k_output_filename}.json")

            gemma_command = (f"{GEMMA_WRAPPER_COMMAND} --json --input "
                             f"{TEMPDIR}/gn2/{k_output_filename}.json -- "
                             f"{GEMMAOPTS} "
                             f"-a {flat_files('genotype/bimbam')}/"
                             f"{genofile_name}_snps.txt "
                             f"-lmm 9 -g {bimbam_geno_filepath} -p "
                             f"{TEMPDIR}/gn2/{pheno_filename}.txt ")

            if covariates != "":
                gemma_command += (f" -c {TEMPDIR}/gn2/"
                                  f"{covar_filename}.txt > "
                                  f"{TEMPDIR}/gn2/{gwa_output_filename}.json")
            else:
                gemma_command += f" > {TEMPDIR}/gn2/{gwa_output_filename}.json"

        run_gemma_wrapper(
            gemma_command, f"{TEMPDIR}/gn2/{gwa_output_filename}.json")
    else:
        gwa_output_filename = output_files

    if use_loco == "True":
        marker_obs = parse_loco_output(this_dataset, gwa_output_filename)
        return marker_obs, gwa_output_filename
    else:
        marker_obs = parse_loco_output(
            this_dataset, gwa_output_filename, use_loco)
        return marker_obs, gwa_output_filename


def gen_pheno_txt_file(this_dataset, genofile_name, vals):
    """Generates phenotype file for GEMMA"""

    filename = "PHENO_" + generate_hash_of_string(this_dataset.name + str(vals)).replace("/", "_")

    with open(f"{TEMPDIR}/gn2/{filename}.txt", "w") as outfile:
        for value in vals:
            if value == "x":
                outfile.write("NA\n")
            else:
                outfile.write(value + "\n")

    return filename


def gen_covariates_file(this_dataset, covariates, samples):
    covariate_list = covariates.split(",")
    covariate_data_object = []
    for covariate in covariate_list:
        this_covariate_data = []
        trait_name = covariate.split(":")[0]
        dataset_name = covariate.split(":")[1]
        if dataset_name == "Temp":
            temp_group = trait_name.split("_")[2]
            dataset_ob = create_dataset(
                dataset_name="Temp", dataset_type="Temp", group_name=temp_group)
        else:
            dataset_ob = create_dataset(covariate.split(":")[1])
        trait_ob = create_trait(dataset=dataset_ob,
                                name=trait_name,
                                cellid=None)
        this_dataset.group.get_samplelist(redis_conn=get_redis_conn())
        trait_samples = this_dataset.group.samplelist
        trait_sample_data = trait_ob.data
        for index, sample in enumerate(trait_samples):
            if sample in samples:
                if sample in trait_sample_data:
                    sample_value = trait_sample_data[sample].value
                    this_covariate_data.append(sample_value)
                else:
                    this_covariate_data.append("-9")
        covariate_data_object.append(this_covariate_data)

    filename = "COVAR_" + generate_hash_of_string(this_dataset.name + str(covariate_data_object)).replace("/", "_")

    with open((f"{TEMPDIR}/gn2/"
               f"{filename}.txt"),
              "w") as outfile:
        for i in range(len(covariate_data_object[0])):
            for this_covariate in covariate_data_object:
                outfile.write(str(this_covariate[i]) + "\t")
            outfile.write("\n")

    return filename


def _resolve_wrapper_output(name, output_filename):
    """Turn a gemma-wrapper result name into a path this process can open.

    The wrapper writes per-chromosome .assoc.txt files into a temporary
    directory of its own, and the JSON's "files" entries are *bare names*
    ("<hash>.7.assoc.txt.assoc.txt").  Without --lmdb it copies those .txt files
    to Dir.tmpdir (i.e. TMPDIR) before it cleans up, but the names stay relative,
    so os.path.isfile() was asking about "<name>" in the web app's working
    directory -- "/" in a container -- and answered no for every chromosome.
    """
    if not name:
        return None
    if os.path.isabs(name):
        return name if os.path.isfile(name) else None
    base = os.path.basename(name)
    for directory in (os.path.dirname(output_filename), TEMPDIR,
                      tempfile.gettempdir(), os.getcwd()):
        candidate = os.path.join(directory, base)
        if os.path.isfile(candidate):
            return candidate
    return None


def parse_loco_output(this_dataset, gwa_output_filename, loco="True"):

    output_filename = f"{TEMPDIR}/gn2/{gwa_output_filename}.json"
    if os.stat(output_filename).st_size == 0:
        return {}

    output_filelist = []
    with open(output_filename) as data_file:
        data = json.load(data_file)

    files = data['files']
    for file in files:
        if len(file) > 2:
            output_filelist.append(file[2])

    included_markers = []
    p_values = []
    marker_obs = []
    previous_chr = 0

    missing = []
    for wanted_name in output_filelist:
        this_file = _resolve_wrapper_output(wanted_name, output_filename)
        if this_file is None:
            # One chromosome's file not being where the wrapper said is worth
            # reporting, but it must not silently truncate the other nineteen.
            missing.append(wanted_name)
            continue
        with open(this_file) as output_file:
            for line in output_file:
                if line.startswith("chr\t"):
                    continue
                else:
                    marker = {}
                    marker['name'] = line.split("\t")[1]
                    if line.split("\t")[0] != "X" and line.split("\t")[0] != "X/Y" and line.split("\t")[0] != "Y" and line.split("\t")[0] != "M":
                        if "chr" in line.split("\t")[0]:
                            marker['chr'] = int(line.split("\t")[0][3:])
                        else:
                            marker['chr'] = int(line.split("\t")[0])
                        if marker['chr'] > int(previous_chr):
                            previous_chr = marker['chr']
                        elif marker['chr'] < int(previous_chr):
                            break
                    else:
                        marker['chr'] = line.split("\t")[0]
                    marker['Mb'] = float(line.split("\t")[2]) / 1000000
                    marker['p_value'] = float(line.split("\t")[10])
                    marker['additive'] = -(float(line.split("\t")[7])/2)
                    if math.isnan(marker['p_value']) or (marker['p_value'] <= 0):
                        marker['lod_score'] = marker['p_value'] = 0
                    else:
                        marker['lod_score'] = -math.log10(marker['p_value'])
                    marker_obs.append(marker)

                    included_markers.append(line.split("\t")[1])
                    p_values.append(float(line.split("\t")[9]))

    if not marker_obs and missing:
        raise RQTLError(
            (f"GEMMA wrote its results, but none of the {len(missing)} files it "
             f"names in {output_filename} could be found (looked for "
             f"{', '.join(missing[:3])}… in {os.path.dirname(output_filename)}, "
             f"{TEMPDIR} and {tempfile.gettempdir()}). That is a server-side "
             "problem: the wrapper's output directory is not where GN2 looks."),
            503)
    if missing:
        logging.warning("GEMMA: %d of %d result files were not found; "
                        "reported %d markers from the rest",
                        len(missing), len(output_filelist), len(marker_obs))
    return marker_obs
