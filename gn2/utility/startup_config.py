# Copyright (C) 2018 Pjotr Prins
# Copyright (C) 2020-2022 Bonface Munyoki
# Copyright (C) 2020 Zachary A. Sloan
# Copyright (C) 2022 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac


from gn2.wqflask import app

from gn2.utility.tools import WEBSERVER_MODE
from gn2.utility.tools import show_settings
from gn2.utility.tools import get_setting_int
from gn2.utility.tools import get_setting
from gn2.utility.tools import get_setting_bool


BLUE = '\033[94m'
GREEN = '\033[92m'
BOLD = '\033[1m'
ENDC = '\033[0m'


def app_config():
    app.config['SESSION_TYPE'] = app.config.get('SESSION_TYPE', 'filesystem')
    if not app.config.get('SECRET_KEY'):
        import os
        app.config['SECRET_KEY'] = str(os.urandom(24))
    mode = WEBSERVER_MODE
    if mode in ["DEV", "DEBUG"]:
        app.config['TEMPLATES_AUTO_RELOAD'] = True
        if mode == "DEBUG":
            app.debug = True

    print("==========================================")
    show_settings()

    port = get_setting_int("SERVER_PORT")

    if get_setting_bool("USE_GN_SERVER"):
        print(f"GN2 API server URL is [{BLUE}GN_SERVER_URL{ENDC}]")
        import requests
        page = requests.get(get_setting("GN_SERVER_URL"))
        if page.status_code != 200:
            raise Exception("API server not found!")
    print(f"GN2 is running. Visit {BLUE}"
          f"[http://localhost:{str(port)}/{ENDC}]"
          f"({get_setting('WEBSERVER_URL')})")
