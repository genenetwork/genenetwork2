"""PWANI branding: the second site.

Fill in the four values below and nothing else needs to change -- the templates
read them through {{ brand.* }}.  The logo and stylesheet are optional: leave
LOGO/CSS empty to inherit this repository's.

TODO(pwani):
  TITLE       the site name as it should appear in <title> and the header
  TAGLINE     the line under the name, e.g. "at Pwani University"
  LOGO        a path under this directory, served at /brand/<file>
  CSS         e.g. "pwani.css" in this directory; it is loaded after the core
              stylesheets, so it can override the palette
  FOOTER_HTML the funding/support paragraph for this site
  CONTACT     a mailto: or a URL for the reader to write to
"""

NAME = "PWANI"
TITLE = "Pwani University GeneNetwork"
TAGLINE = "Pwani University, Kenya"
LOGO = "/brand/pwani-university-logo1.png"   # from pu.ac.ke
FAVICON = "/brand/pwani-university-logo1.png"   # the university mark, same file
CSS = ["/brand/pwani.css"]
# The funding paragraph.  The repository's own text names UT CITG, NIGMS, NSF,
# NIDA, NIA, NIAAA and NCI BIRN -- true of the UTHSC site, not of this one.  This
# says only what is certain; replace it with the real support text when you have
# it.
FOOTER_HTML = (
    "Pwani University GeneNetwork is hosted and operated by Pwani University, "
    "Kenya, and runs the free software developed by the GeneNetwork project.")
CONTACT = None
URL = "https://pu.ac.ke/"    # clicking the mark goes to the university

# "This site is currently operated by ..." in the footer: the people who run this
# mirror, not the list the repository carries.
OPERATORS = [
    "Bonface Munyoki",
    "Felix Lisso",
    "Johannes Medagbe",
    "Alex Mwangi",
    "Sammy Wambua",
]
