# Copyright (C) 2016 Pjotr Prins
# Copyright (C) 2021 Bonface Munyoki
# Copyright (C) 2023 Arun Isaac

# Call external program

import os
import sys
import subprocess


def shell(command):
    if subprocess.call(command, shell=True) != 0:
        raise Exception("ERROR: failed on " + command)
