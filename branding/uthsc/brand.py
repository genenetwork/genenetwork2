"""UTHSC branding: GeneNetwork as it is served today.

This is the repository's own brand, so the values match BRAND in
gn2/default_settings.py.  It exists as a file (rather than being implied) so a
deployment can say WEBSERVER_BRANDING=uthsc and get exactly this, and so the two
brands can be diffed against each other.
"""

NAME = "GeneNetwork"
TITLE = "GeneNetwork"
TAGLINE = "at UTHSC"
LOGO = "/static/new/images/CITGLogo.png"
FAVICON = "/static/new/images/CITGLogo-CD.png"
CSS = []
FOOTER_HTML = None      # None: the funding paragraph the base template carries
CONTACT = None
