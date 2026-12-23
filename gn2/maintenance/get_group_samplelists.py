# Copyright (C) 2013-2015, 2017-2019, 2026 Zachary A. Sloan
# Copyright (C) 2016 Pjotr Prins
# Copyright (C) 2020-2021 Bonface Munyoki
# Copyright (C) 2023 Arun Isaac

import os
import json
import glob
import gzip
from pathlib import Path

from gn2.base import webqtlConfig


def get_samplelist(file_type, geno_file):
    if file_type == "geno":
        return get_samplelist_from_geno(geno_file)
    elif file_type == "plink":
        return get_samplelist_from_plink(geno_file)


def get_samplelist_from_json(group_name):
    """
    Get the main samplelist for a group from its JSON file.
    Returns the samplelist from the group's {group_name}.json file,
    or None if the file or field doesn't exist.
    """
    try:
        genotype_dir = webqtlConfig.GENODIR
        json_file = Path(genotype_dir) / f"{group_name}.json"

        if not json_file.exists():
            return None

        with open(json_file) as f:
            data = json.load(f)

        # Return the top-level samplelist field if it exists
        return data.get('samplelist', None)
    except Exception as e:
        print(f"Error reading samplelist from {group_name}.json: {e}")
        return None


def get_samplelist_from_geno(genofilename):
    if genofilename is None:
        # The dataset's genotype file is not on this server; say so instead of
        # raising "unsupported operand type(s) for +: 'NoneType' and 'str'".
        raise FileNotFoundError(
            "no genotype file for this group in " + webqtlConfig.GENODIR)
    if os.path.isfile(genofilename + '.gz'):
        genofilename += '.gz'
        genofile = gzip.open(genofilename)
    else:
        genofile = open(genofilename)

    for line in genofile:
        line = line.strip()
        if not line:
            continue
        if line.startswith(("#", "@")):
            continue
        break

    headers = line.split("\t")

    if headers[3] == "Mb":
        samplelist = headers[4:]
    else:
        samplelist = headers[3:]
    return samplelist


def get_samplelist_from_db(group_name):
    """Get the main samplelist for a group from the database.

    Last resort, for a deployment that has the database but not the genotype
    files: the search results page needs the group's strains to lay its columns
    out, and a read-only database answers that question (Strain joined to
    StrainXRef through the group's InbredSet).

    The order is by strain name, which is *not* the column order of a .geno
    file.  That is fine for showing values -- they are joined by strain name --
    and it is why the file-based lists are still tried first: mapping reads
    genotypes positionally.
    """
    # Imported here: gn2.utility.tools pulls in the whole settings machinery,
    # and this module is imported from webqtlConfig itself.
    from gn_libs.mysqldb import database_connection
    from gn2.utility.tools import get_setting

    with database_connection(get_setting("SQL_URI")) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT Id FROM InbredSet WHERE Name = %s", (group_name,))
        row = cursor.fetchone()
        if not row:
            return None
        cursor.execute(
            "SELECT Strain.Name FROM Strain, StrainXRef "
            "WHERE StrainXRef.StrainId = Strain.Id "
            "AND StrainXRef.InbredSetId = %s ORDER BY Strain.Name",
            (row[0],))
        samplelist = [result[0] for result in cursor.fetchall()]
    return samplelist or None


def get_samplelist_from_plink(genofilename):
    genofile = open(genofilename)

    samplelist = []
    for line in genofile:
        line = line.split(" ")
        samplelist.append(line[1])

    return samplelist
