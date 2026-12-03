"""Layer offline Bootstrap below the accepted 0.12.4 design and semantics."""
from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[2]

def assets():
    # Alias selectors, never declarations. The real planner keeps its source CSS.
    css = (ROOT / 'finance_dashboard/apple-ui.css').read_text()
    css = css.replace('.metric .value', '.card strong').replace('.metric .label', '.card small').replace('.metric small', '.card p')
    aliases = {'metric':'card', 'metrics':'cards', 'presets':'scenarioActions', 'viewtabs':'modeTabs', 'tabs':'modeTabs'}
    css = re.sub(r'\.(' + '|'.join(aliases) + r')(?![\w-])', lambda m: '.' + aliases[m[1]], css)
    css = css.replace('#finance-period-controls', 'body')
    return bootstrap_css() + '\n' + css + '\n' + (ROOT / 'ui/shared/theme.css').read_text() + '\n' + (ROOT/'ui/shared/modules.css').read_text(), ''

def bootstrap_css():
    # Unlayered domain/design rules win over the framework, irrespective of
    # specificity. In particular, transfer-up/down colors must never be removed.
    return '@layer bootstrap {' + (ROOT / 'ui/vendor/bootstrap-5.3.8.min.css').read_text() + '}'

def enhance(html, embedded=False):
    if 'id="planner-framework"' in html:
        return html
    block = '<style id="planner-framework">' + bootstrap_css() + '</style><style id="planner-modules">'+(ROOT/'ui/shared/modules.css').read_text()+'</style>'
    # Preserve every original style and script block. No class mutation script.
    match = re.search(r'<style\b', html)
    if match:
        return privacy(html[:match.start()] + block + html[match.start():])
    return privacy(html + block)


def privacy(html):
    if 'id="finance-privacy-assets"' in html:return html
    block='<style id="finance-privacy-assets">'+(ROOT/'ui/shared/privacy.css').read_text()+'</style><script>'+(ROOT/'ui/shared/privacy.js').read_text()+'</script>'
    return html+block
