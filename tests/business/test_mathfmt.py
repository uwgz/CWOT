"""Formulas in the Notes: the small TeX-like notation becomes safe HTML."""
from app.routes.business.notes.guide import GUIDE
from app.utils.mathfmt import math, plain


def test_fractions_sums_subscripts_and_bars():
    html = str(math(r"\bar{F} = \frac{1}{m} \sum_{j=1}^{m} (OpEx_{j} + W_{j})"))
    assert '<span class="mbar"><i>F</i></span>' in html
    assert '<span class="mfrac"><span>1</span><span><i>m</i></span></span>' in html
    assert '<span class="msig">Σ</span>' in html and "OpEx<sub><i>j</i></sub>" in html   # words stay upright
    assert plain(r"V = \sum_{i=1}^{n} q_{i}") == "V = i=1 n q i"


def test_nothing_can_inject_html():
    html = str(math('<script>alert(1)</script> & \\text{<b>}'))
    assert "<script>" not in html and "<b>" not in html and "&lt;" in html


def test_every_formula_in_the_notes_renders_and_explains_its_letters():
    for section in GUIDE:
        for term in section["terms"]:
            for line in term.get("formula", []) + [s for s, _ in term.get("where", [])]:
                html = str(math(line))
                assert "{" not in html and "}" not in html and "\\" not in html, (term["id"], line)


def test_every_formula_tree_renders_down_to_its_leaves():
    from app.routes.business.notes.trees import TREES, flatten

    def leaves_marked(node):
        if not node["kids"]:
            assert node["mark"], node["f"]                 # every branch ends in typed / choice / count / see
        for kid in node["kids"]:
            leaves_marked(kid)

    for tree in TREES:
        leaves_marked(tree["root"])
        for line in flatten(tree["root"])[::2] + tree["after"]:
            html = str(math(line))
            assert "{" not in html and "}" not in html and "\\" not in html, (tree["id"], line)
