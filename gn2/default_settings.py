# Copyright (C) 2016-2020, 2024-2025 Pjotr Prins
# Copyright (C) 2018-2020 Zachary A. Sloan
# Copyright (C) 2020 Arthur Centeno
# Copyright (C) 2020-2021, 2023 Bonface Munyoki
# Copyright (C) 2021-2026 Frederick Muriuki Muriithi
# Copyright (C) 2022-2023 Arun Isaac
# Copyright (C) 2024 John Nduli

# Default settings file defines a single Flask process for the Python
# webserver running in developer mode with limited console
# output. Copy this file and run it from ./bin/genenetwork2 configfile
#
# Note: these settings are fetched in ./wqflask/utilities/tools.py
# which has support for overriding them through environment variables,
# e.g.
#
#   env LOG_SQL=True USE_REDIS=False ./bin/genenetwork2
#   env LOG_LEVEL=DEBUG ./bin/genenetwork2 ~/gn2_settings.py
#
# Typically you need to set GN2_PROFILE too.
#
# Note also that in the near future we will additionally fetch
# settings from a JSON file
#
# Note: values for False and 0 have to be strings here - otherwise
# Flask won't pick them up
#
# For GNU Guix deployment also check the paths in
#
#  ~/.guix-profile/lib/python3.8/site-packages/genenetwork2-2.0-py2.7.egg/gn2/default_settings.py

import os
import sys
import hashlib

GN_VERSION = "3.12-rc1" # sync up with GN2

# Basic flask settings: https://flask.palletsprojects.com/en/stable/config/
SECRET_KEY = ""
MAX_CONTENT_LENGTH = None # No limit: control with Nginx
# The JSON API (/api/v_pre1/...) wants a GeneNetwork token, issued by the auth
# server at AUTH_SERVER_URL.  Set to False only where no auth server exists.
API_REQUIRES_GN_TOKEN = True

# Say so in the page: a debug deployment turns the navigation bar dark red and
# tags the home link "(DEBUG)", so a test instance cannot be mistaken for
# production in a screenshot or a shared URL.  The dev containers set it.
DEBUG_BANNER = False
MAX_FORM_MEMORY_SIZE = 10 * 1024 * 1024 # 1MB
MAX_FORM_PARTS = 1000 # Max number of fields

# Redis
REDIS_URL = "redis://:@localhost:6379/0"

# gn2-proxy
GN2_PROXY = "http://localhost:8080"

# GN PROXY
GN_PROXY_URL="https://genenetwork.org/gn3-proxy/"

# ---- MySQL

SQL_URI = "mysql://gn2:mysql_password@localhost/db_webqtl_s"
SQL_ALCHEMY_POOL_RECYCLE = 3600
GN_SERVER_URL = "http://localhost:8880/api/" # REST API server
GN_GUILE_SERVER_URL="http://localhost:8091/" # Guile API endpoint
AUTH_SERVER_URL="http://localhost:8081/"
GN2_BASE_URL = "https://genenetwork.org/" # to pick up REST API
GN2_BRANCH_URL = GN2_BASE_URL

# ---- Flask configuration (see website)
TRAP_BAD_REQUEST_ERRORS = True
SECURITY_CONFIRMABLE = True
SECURITY_TRACKABLE = True
SECURITY_REGISTERABLE = True
SECURITY_RECOVERABLE = True
SECURITY_EMAIL_SENDER = "no-reply@genenetwork.org"
SECURITY_POST_LOGIN_VIEW = "/thank_you"

SERVER_PORT = 5003

SECRET_HMAC_CODE = '\x08\xdf\xfa\x93N\x80\xd9\\H@\\\x9f`\x98d^\xb4a;\xc6OM\x946a\xbc\xfc\x80:*\xebc'

GITHUB_CLIENT_ID = "UNKNOWN"
GITHUB_CLIENT_SECRET = "UNKNOWN"
GITHUB_AUTH_URL = "https://github.com/login/oauth/authorize"
GITHUB_API_URL = "https://api.github.com/user"

ORCID_CLIENT_ID = "UNKNOWN"
ORCID_CLIENT_SECRET = "UNKNOWN"
ORCID_AUTH_URL = "https://orcid.org/oauth/authorize"
ORCID_TOKEN_URL = "https://orcid.org/oauth/token"

ELASTICSEARCH_HOST = "localhost"
ELASTICSEARCH_PORT = '9200'

SMTP_CONNECT = "localhost"
SMTP_USERNAME = "UNKNOWN"
SMTP_PASSWORD = "UNKNOWN"


# The front page's link groups, as data.  A brand overrides the groups it wants
# (``brand.py`` sets LINKS = {"gn2": {...}} and the rest are inherited); the keys
# are only labels for the merge, and LINKS_ORDER fixes the order on the page.
LINKS_DEFAULT = {
    "github": {"heading": "Github", "items": [
        {"label": "GN2 Source Code",
         "url": "https://github.com/genenetwork/genenetwork2"},
        {"label": "GN3 Source Code",
         "url": "https://github.com/genenetwork/genenetwork3"},
        {"label": "System Maintenance Code",
         "url": "https://github.com/genenetwork/sysmaintenance"},
    ]},
    "gn2": {"heading": "GeneNetwork 2", "items": [
        {"label": "Main website", "url": "https://genenetwork.org/",
         "note": "at UTHSC"},
        {"label": "Mirror", "url": "https://genenetwork.pu.ac.ke/",
         "note": "at Pwani University"},
    ]},
    "gn1": {"heading": "GeneNetwork 1", "items": [
        {"label": "No longer available",
         "url": "/gn1?feature=the%20GeneNetwork%201%20main%20website"},
    ]},
    "affiliates": {"heading": "Affiliates", "items": [
        {"label": "Systems Genetics", "url": "https://systems-genetics.org/",
         "note": "at EPFL"},
        {"label": "GeneWeaver", "url": "https://www.geneweaver.org/",
         "note": "at Jackson Laboratory"},
        {"label": "PhenoGen", "url": "https://phenogen.org/",
         "note": "at University of Colorado"},
        {"label": "WebGestalt", "url": "https://www.webgestalt.org/",
         "note": "at Baylor"},
    ]},
    "portals": {"heading": "GeneNetwork hosted portals", "items": [
        {"label": "GeneCup: Mining PubMed for Gene Relationships using Custom Ontologies",
         "url": "https://genecup.org/"},
    ]},
}

LINKS_ORDER = ["github", "gn2", "gn1", "affiliates", "portals"]

# ---- Behavioural settings (defaults) note that logger and log levels can
#      be overridden at the module level and with enviroment settings
WEBSERVER_MODE = 'DEV'     # Python webserver mode (DEBUG|DEV|PROD)
WEBSERVER_BRANDING = None   # brand name; see BRAND below and WEBSERVER_BRANDING_DIR
WEBSERVER_BRANDING_DIR = None   # directory holding one subdirectory per brand
# The branding vocabulary.  Every template that shows a site name, a logo or the
# funding text reads it from here, so a deployment is rebranded by setting
# WEBSERVER_BRANDING (and pointing WEBSERVER_BRANDING_DIR at a directory with a
# <name>/brand.py in it) rather than by editing templates.  The defaults are
# what this repository shows when no brand is selected.
BRAND = {
    "name": None,                                   # None = the default brand
    "title": "GeneNetwork",                         # <title> and the header
    "tagline": None,
    "logo": "/static/new/images/CITGLogo.png",      # header
    "favicon": "/static/new/images/CITGLogo-CD.png",
    "css": [],                                      # extra stylesheets, loaded last
    "footer_html": None,                            # None = the template's own text
    "contact": None,
    "url": None,          # the brand's own site; the mark links to it if set
    "operators": None,    # names for "This site is currently operated by ...";
                          # None = the list the base template carries
    "links": None,        # front-page link groups to override; merged per group
                          # over LINKS_DEFAULT
}
WEBSERVER_DEPLOY = None     # Deployment specifics (nyi)
WEBSERVER_URL = "http://localhost:" + str(SERVER_PORT) + "/" # external URL

LOG_LEVEL = 'WARNING' # Logger mode (DEBUG|INFO|WARNING|ERROR|CRITICAL)
LOG_LEVEL_DEBUG = '0'       # logger.debugf log level (0-5, 5 = show all)
LOG_SQL = 'False'   # Log SQL/backend and GN_SERVER calls
LOG_SQL_ALCHEMY = 'False'
LOG_BENCH = True      # Log bench marks

USE_REDIS = True      # REDIS caching (note that redis will be phased out)
USE_GN_SERVER = 'False'   # Use GN_SERVER SQL calls
HOME = os.environ['HOME']

# ---- Default locations
# base dir for all static data files
GENENETWORK_FILES = HOME + "/genotype_files"

# ---- Path overrides for Genenetwork - the defaults are normally
#      picked up from Guix or in the HOME directory

# TMPDIR is normally picked up from the environment
# PRIVATE_FILES = HOME+"/gn2_private_data" # private static data files (unused)

# ---- Local path to JS libraries - for development modules (only)
JS_GN_PATH = os.environ['HOME'] + "/genenetwork/javascript"

# ---- GN2 Executables (overwrite for testing only)
# PLINK_COMMAND = str.strip(os.popen("which plink2").read())
# GEMMA_COMMAND = str.strip(os.popen("which gemma").read())
REAPER_COMMAND = os.environ['GN2_PROFILE'] + "/bin/qtlreaper"
CORRELATION_COMMAND = os.environ["GN2_PROFILE"] + "/bin/correlation_rust"
# GEMMA_WRAPPER_COMMAND = str.strip(os.popen("which gemma-wrapper").read())

OAUTH2_CLIENT_ID="0bbfca82-d73f-4bd4-a140-5ae7abb4a64d"
OAUTH2_CLIENT_SECRET="yadabadaboo"
AUTH_SERVER_SSL_PUBLIC_KEY = "/absolute/path/to/ssl_public_key.pem"
SSL_PRIVATE_KEY = "/absolute/path/to/ssl-private-key.pem"

SESSION_PERMANENT = True
PERMANENT_SESSION_LIFETIME = 691200 # 8 days
SESSION_USE_SIGNER = True
SESSION_TYPE = "cachelib"
## --- Settings for CacheLib session type --- ##
## --- These are on flask-session config variables --- ##
## --- https://cachelib.readthedocs.io/en/stable/file/ --- ##
SESSION_FILESYSTEM_CACHE_PATH = "./flask_session"
SESSION_FILESYSTEM_CACHE_THRESHOLD = 500
SESSION_FILESYSTEM_CACHE_TIMEOUT = 300
SESSION_FILESYSTEM_CACHE_MODE = 0o600
SESSION_FILESYSTEM_CACHE_HASH_METHOD = hashlib.md5
## --- END: Settings for CacheLib session type --- ##


# BEGIN: JSON WEB KEYS #####
JWKS_ROTATION_AGE_DAYS = 7 # Days (from creation) to keep a JWK in use.
JWKS_DELETION_AGE_DAYS = 14 # Days (from creation) to keep a JWK around before deleting it.
# END: JSON WEB KEYS #####


## ----- PROFILING ----- ##
## To troubleshoot performance issues, we need to be able to run the application
## under a profiler.
## The following settings are provided to help toggle the profiler on or off.
##
## **DO NOT CHANGE THESE VALUES HERE!!!** — rather, override the settings in
## environment-specific settings file(s).
RUN_UNDER_PROFILER = False
PROFILER_SETTINGS = {
    # Allowed keys are:
    #
    # - stream: A stream, such as sys.stdout, where statistics are written
    # - sort_by: ...
    # - restrictions: ...
    # - profile_dir: path where profiler saves data files
    # - filename_format: ...
    #
    # See https://werkzeug.palletsprojects.com/en/stable/middleware/profiler/
    # for more information on the profiler.
}
## ----- END: PROFILING ----- ##


## ----- Allow Xapian search for searching ----- ##
USE_XAPIAN_SEARCH = True # By default, this is true.
