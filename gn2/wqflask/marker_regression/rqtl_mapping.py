# Copyright (C) 2016 Pjotr Prins
# Copyright (C) 2016, 2018, 2020-2022, 2026 Zachary A. Sloan
# Copyright (C) 2020-2022 Bonface Munyoki
# Copyright (C) 2020 Danny Arends
# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2023-2024 Frederick Muriuki Muriithi
# Copyright (C) 2024-2025 Alexander Kabui

import csv
import hashlib
import io
import json
import requests
import shutil
import hashlib
from typing import Dict
from typing import List
from typing import Optional
from typing import TextIO
from urllib.parse import urljoin

import numpy as np

from gn3.debug import __pk__

from gn2.base.webqtlConfig import TMPDIR
from gn2.base.trait import create_trait
from gn2.utility.redis_tools import get_redis_conn
from gn2.utility.tools import locate, get_setting, GN3_LOCAL_URL
from gn_libs.mysqldb import database_connection
from gn2.utility.redis_tools import get_redis_conn

Redis = get_redis_conn()


def read_csv_to_dict(csv_file, delimiter=","):
    # please you csv should have headers
    with open(csv_file, "r",encoding="UTF-8") as file_handler:
        return [{k: v for k, v in row.items()}
             for row in csv.DictReader(filter(lambda line : not line.startswith("#"), file_handler),
                                       skipinitialspace=True, delimiter = delimiter)]


def get_input_hash(metadata):
    """Given a set of dict input generate the  hash"""
    dhash = hashlib.md5()
    metadata_bytes = json.dumps(metadata).encode("utf-8")
    dhash.update(metadata_bytes)
    return dhash.hexdigest()
    
class RQTLError(Exception):
    def __init__(self, message="rqtlerror", status_code=400, log =""):
        self.message = message
        self.status_code = status_code
        self.log = log
        super().__init__(self.message, self.status_code,self.log)


def run_rqtl2(metadata, pheno_file, run_id, group="bxd", use_cache=False):
    try:
        # Locate and load files
        # assumes these files are already in this csv format for example genotypes_files/bxd/bxd_geno.csv

        results = {}
        for (key, value) in metadata.items():
            if str(value).endswith(".csv") and key not in ["pheno", "pheno_file"]:
                # handle pheno data separately
                metadata_name = f"{key}_data"
                results[metadata_name] = read_csv_to_dict(locate(name=f"{value}",
                                            subdir=group))
        metadata = {**metadata, **results}
        metadata["pheno_data"] = read_csv_to_dict(pheno_file, "\t")
        # for uniformity with gn3 api duplicate some of the metadata 
        metadata["geno_codes"] = metadata["genotypes"]
        metadata["physical_map_data"] = metadata["pmap_data"]
        metadata["geno_map_data"] = metadata["gmap_data"]
        hash_string = get_input_hash(metadata)
        response = Redis.get(f"GN3_RQTL2_{hash_string}")
        
        if response and use_cache:
            return json.loads(response)
        else:
            response = requests.post(urljoin(GN3_LOCAL_URL,
                                         f"/api/rqtl2/compute?id={run_id}"), json=metadata)
            response.raise_for_status()
            results = response.json()
            # enable caching only for do dataset
            Redis.set(f"GN3_RQTL2_{hash_string}", json.dumps(results), ex=7*24*60*60)
            return results

    except requests.HTTPError as error:
        error_results = response.json()
        raise RQTLError(f'{str(error)}---{error_results.get("msg","")}',
                        response.status_code, error_results.get("log","")) from error
    except requests.RequestException as excp:
        raise excp
    

def run_rqtl(trait_name, vals, samples, dataset, pair_scan,
            mapping_scale, model, method, num_perm, perm_strata_list,
            do_control, control_marker, manhattan_plot, cofactors, run_id="",
            use_rqtl2=False, geno_file=None):
    """Run R/qtl by making a request to the GN3 endpoint and reading in the output file(s)"""

    pheno_file = write_phenotype_file(trait_name, samples, vals, dataset, cofactors, perm_strata_list)
    if geno_file is None:
        if dataset.group.genofile:
            geno_file = locate(dataset.group.genofile, "genotype")
            wanted_geno = dataset.group.genofile
        else:
            geno_file = locate(dataset.group.name + ".geno", "genotype")
            wanted_geno = dataset.group.name + ".geno"
    else:
        wanted_geno = geno_file

    if geno_file is None:
        # requests drops a None value from the form, so GN3 used to answer
        # 500 "BadRequestKeyError: geno_file" and this function then died on
        # rqtl_output['results'].  Say which file is missing instead.
        raise RQTLError(
            f"R/qtl needs the genotype file {wanted_geno} for group "
            f"{dataset.group.name}, and this server does not have it.",
            503)

    post_data = {
        "pheno_file": pheno_file,
        "geno_file": geno_file,
        "model": model,
        "method": method,
        "nperm": num_perm,
        "scale": mapping_scale
    }

    if pair_scan:
        post_data["pairscan"] = True

    if cofactors:
        covarstruct_file = write_covarstruct_file(cofactors)
        post_data["covarstruct"] = covarstruct_file

    if str(do_control).lower() == "true" and control_marker:
        post_data["control"] = control_marker

    if not manhattan_plot and not pair_scan:
        post_data["interval"] = True
    if cofactors:
        post_data["addcovar"] = True

    if perm_strata_list:
        post_data["pstrata"] = True
    if use_rqtl2:
        group = dataset.group.name.lower()
        with open(locate(name=f"{group}.json", subdir=group), encoding="utf-8") as file_handler:
            rqtl2_metadata = json.load(file_handler)
        rqtl_output = run_rqtl2({**post_data, **rqtl2_metadata}, pheno_file, run_id,dataset.group.name.lower(), use_cache=True)
        if num_perm > 0:
            perm_results, suggestive, significant = process_rqtl2_permutations(rqtl_output)
            return perm_results, suggestive, significant, rqtl_output["qtl_results"]
        return rqtl_output["qtl_results"]
    else:
        # use rqtl1
        response = requests.post(
            urljoin(GN3_LOCAL_URL, f"/api/rqtl/compute?id={run_id}"),
            data=post_data)
        if not response.ok:
            # GN3 answers an error as {"error": ..., "error_description": ...,
            # "trace": ...}; indexing ['results'] on that raised a bare
            # KeyError: 'results', which told nobody anything.
            try:
                payload = response.json()
            except ValueError:
                payload = {"error_description": response.text[:400]}
            raise RQTLError(
                (f"R/qtl (GN3 /api/rqtl/compute) answered "
                 f"{response.status_code}: {payload.get('error', '')}: "
                 f"{payload.get('error_description', '')}"),
                response.status_code,
                payload.get("trace", ""))
        rqtl_output = __pk__("R/qtl or Pair-Scan results", response.json())
        if "results" not in rqtl_output:
            raise RQTLError(
                ("R/qtl answered without any results "
                 f"({', '.join(rqtl_output) or 'empty answer'}); the run did "
                 "not produce a mapping."),
                503)
    if num_perm > 0:
        # get permutation results
        return rqtl_output['perm_results'], rqtl_output['suggestive'], rqtl_output['significant'], rqtl_output['results']
    else:
        return rqtl_output['results']

def process_rqtl2_permutations(results):
    significance = results["permutation_results"]['significance']
    perm_results = results["permutation_results"]["perm_results"]
    suggestive =float (significance["0.63"][0])
    significant = float(significance["0.05"][0])
    perm_values = [perm_results[key] for key in sorted(perm_results, key=int)]
    return perm_values, suggestive, significant


def get_hash_of_textio(the_file: TextIO) -> str:
    """Given a StringIO, return the hash of its contents"""

    the_file.seek(0)
    hash_of_file = hashlib.md5(the_file.read().encode()).hexdigest()
    hash_of_file = hash_of_file.replace("/", "_") # Replace / with _ to prevent issue with filenames being translated to directories

    return hash_of_file


def write_covarstruct_file(cofactors: str) -> str:
    """
    Given list of cofactors (as comma-delimited string), write
    a comma-delimited file where the first column consists of cofactor names
    and the second column indicates whether they're numerical or categorical
    """
    trait_datatype_json = None
    with database_connection(get_setting("SQL_URI")) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT value FROM TraitMetadata WHERE type='trait_data_type'")
        trait_datatype_json = json.loads(cursor.fetchone()[0])

    covar_struct_file = io.StringIO()
    writer = csv.writer(covar_struct_file, delimiter="\t", quoting = csv.QUOTE_NONE)
    for cofactor in cofactors.split(","):
        datatype = trait_datatype_json[cofactor] if cofactor in trait_datatype_json else "numerical"
        cofactor_name = cofactor.split(":")[0]
        writer.writerow([cofactor_name, datatype])

    hash_of_file = get_hash_of_textio(covar_struct_file)
    file_path = TMPDIR + hash_of_file + ".csv"

    with open(file_path, "w") as fd:
        covar_struct_file.seek(0)
        shutil.copyfileobj(covar_struct_file, fd)

    return file_path


def write_phenotype_file(trait_name: str,
                         samples: List[str],
                         vals: List,
                         dataset_ob,
                         cofactors: Optional[str] = None,
                         perm_strata_list: Optional[List] = None) -> TextIO:
    """Given trait name, sample list, value list, dataset ob, and optional string
    representing cofactors, return the file's full path/name

    """
    cofactor_data = cofactors_to_dict(cofactors, dataset_ob, samples)

    pheno_file = io.StringIO()
    writer = csv.writer(pheno_file, delimiter="\t", quoting=csv.QUOTE_NONE)

    header_row = ["Samples", trait_name]
    header_row += [cofactor for cofactor in cofactor_data]
    if perm_strata_list:
        header_row.append("Strata")

    writer.writerow(header_row)
    for i, sample in enumerate(samples):
        this_row = [sample]
        if vals[i] != "x":
            this_row.append(str(round(float(vals[i]), 3)))
        else:
            this_row.append("NA")
        for cofactor in cofactor_data:
            this_row.append(cofactor_data[cofactor][i])
        if perm_strata_list:
            this_row.append(perm_strata_list[i])
        writer.writerow(this_row)

    hash_of_file = get_hash_of_textio(pheno_file)
    file_path = TMPDIR + hash_of_file + ".csv"

    with open(file_path, "w") as fd:
        pheno_file.seek(0)
        shutil.copyfileobj(pheno_file, fd)

    return file_path


def cofactors_to_dict(cofactors: str, dataset_ob, samples) -> Dict:
    """Given a string of cofactors, the trait being mapped's dataset ob,
    and list of samples, return cofactor data as a Dict

    """
    cofactor_dict = {}
    if cofactors:
        dataset_ob.group.get_samplelist(redis_conn=get_redis_conn())
        sample_list = dataset_ob.group.samplelist
        for cofactor in cofactors.split(","):
            cofactor_name, cofactor_dataset = cofactor.split(":")
            if cofactor_dataset == dataset_ob.name:
                cofactor_dict[cofactor_name] = []
                trait_ob = create_trait(dataset=dataset_ob,
                                        name=cofactor_name)
                sample_data = trait_ob.data
                for index, sample in enumerate(samples):
                    if sample in sample_data:
                        sample_value = str(round(float(sample_data[sample].value), 3))
                        cofactor_dict[cofactor_name].append(sample_value)
                    else:
                        cofactor_dict[cofactor_name].append("NA")
    return cofactor_dict
