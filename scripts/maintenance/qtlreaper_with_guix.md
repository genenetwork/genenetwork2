To run the QTLReaper scripts (for example `QTL_Reaper_v6.py`):

The maintenance manifest installs Python 3, `python-mysqlclient` and
`rust-qtlreaper` (the latter from the `guix-bioinformatics` channel's
`(gn packages genenetwork-rust)` module). `QTL_Reaper_v6.py` no longer imports
the Python 2 `reaper` extension; it invokes the `qtlreaper` binary as a
subprocess.

Download the manifest file here - https://github.com/genenetwork/genenetwork2/blob/master/scripts/maintenance/manifest.scm

Create the guix profile:

If updated guix doesn't already exist:

Get channels.scm from ci.genenetwork.org/channels.scm
```bash
guix pull -C channels.scm -p ~/opt/guix-current
```

Create profile:
```bash
~/opt/guix-current/bin/guix package -m manifest.scm -p ~/opt/qtlreaper-profile
```

Source profile:
```bash
unset GUIX_PROFILE
source ~/opt/qtlreaper-profile/etc/profile
```

Then the script should run with the `qtlreaper` binary on `PATH`. If it is not
on `PATH`, pass it explicitly:

```bash
python3 QTL_Reaper_v6.py --qtlreaper /path/to/qtlreaper dbconfig \
    /gnshare/gn/web/genotypes/ 1234
```

The script prints its phase and progress to stdout (flushed), including when it
is fetching probe rows, when it starts `qtlreaper`, and when it updates the
database.

To keep the intermediate `traits.tsv`, `output.tsv` and permutation files for
debugging, pass a temporary directory:

```bash
python3 QTL_Reaper_v6.py --temp-dir /path/to/keep-temp dbconfig \
    /gnshare/gn/web/genotypes/ 1234
```

Each freeze gets its own `qtlreaper-<freeze-id>-...` subdirectory under that
path. The script leaves those directories for you to clean up. Without
`--temp-dir`, it uses normal auto-cleaned temporary storage.
