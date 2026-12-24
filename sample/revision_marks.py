"""
Revision markers for the sample manuscript.

Maps reviewer comment IDs to keyword phrases. Any paragraph containing
one of these phrases will be rendered in RED in the revised manuscript,
making it easy for reviewers to find addressed changes.
"""

REVISION_MARKS = {
    "R1.1": ["describe no real structure"],
    "R1.2": ["illustrative coefficients"],
    "R1.3": ["number of samples"],
    "R1.4": ["synthetic data cannot"],
    "R2.1": ["constant-frequency baseline"],
    "R2.2": ["inserted by the script"],
    "R2.3": ["cointegration is one way"],
    "R2.4": ["reproducibility", "make_figures.py (seed 7)"],
}
