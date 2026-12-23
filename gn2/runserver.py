# Copyright (C) 2012 Sam Ockman
# Copyright (C) 2012-2015, 2017 Zachary A. Sloan
# Copyright (C) 2015 Artem Tarasov
# Copyright (C) 2015 Danny Arends
# Copyright (C) 2015-2019 Pjotr Prins
# Copyright (C) 2020-2022, 2025 Bonface Munyoki
# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2023-2024 Frederick Muriuki Muriithi

# Starts the webserver with the ./bin/genenetwork2 command
#
# This uses Werkzeug WSGI, see ./run_gunicorn.py for the alternative
#
# Please note, running with host set externally below combined with
# debug mode is a security risk unless you have a firewall setup, e.g.
#
# /sbin/iptables -A INPUT -p tcp -i eth0 -s ! 71.236.239.43 --dport 5003 -j DROP

from gn2.gn2_main import app
from gn2.utility.startup_config import app_config
from gn2.utility.tools import WEBSERVER_MODE, SERVER_PORT
from gn_libs.http_logging import SilentHTTPHandler

import logging

BLUE = '\033[94m'
GREEN = '\033[92m'
BOLD = '\033[1m'
ENDC = '\033[0m'

app_config()

werkzeug_logger = logging.getLogger('werkzeug')
node = "CD" if WEBSERVER_MODE in ("DEBUG", "DEV") else "Production"
sheepdog_port = app.config.get("SHEEPDOG_PORT", 5050)

http_handler = SilentHTTPHandler(
    endpoint = f"http://localhost:{sheepdog_port}/emit/{node}/genenetwork2"
)
app.logger.addHandler(http_handler)
werkzeug_logger.addHandler(http_handler)

if WEBSERVER_MODE == 'DEBUG':
    app.debug = True
    app.run(host='0.0.0.0',
            port=SERVER_PORT,
            debug=True,
            use_debugger=False,
            threaded=True,
            processes=0,
            use_reloader=True)
elif WEBSERVER_MODE == 'DEV':
    werkzeug_logger.setLevel(logging.WARNING)
    app.run(host='0.0.0.0',
            port=SERVER_PORT,
            debug=False,
            use_debugger=False,
            threaded=True,
            processes=0,
            use_reloader=True)
else:  # staging/production modes
    app.run(host='0.0.0.0',
            port=SERVER_PORT,
            debug=False,
            use_debugger=False,
            threaded=True,
            processes=0,
            use_reloader=True)
