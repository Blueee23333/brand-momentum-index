import json, re, pathlib
src = pathlib.Path('/home/claude/dash_v4'); data = pathlib.Path('/home/claude/brand-momentum_fork/outputs/v4_index/dashboard')
ids = {'current':'brand_momentum_current.csv','weekly':'brand_momentum_weekly.csv','models':'model_accuracy.csv',
       'backtest':'backtest_weekly.csv','loadings':'pca_loadings.csv','cusum':'cusum_shifts.csv','season':'season_weekly.csv'}
blob = {k:(data/v).read_text() for k,v in ids.items()}
html = (src/'index.html').read_text()
css = (src/'style.css').read_text() + pathlib.Path('extra.css').read_text()
d3 = pathlib.Path('/opt/npm-tools/node_modules/d3/dist/d3.min.js').read_text()
html = re.sub(r'<meta name="dash-[^>]*>\s*', '', html)
html = html.replace('<link rel="stylesheet" href="style.css">', '')
scripts = ''.join(f'<script>{s}</script>\n' for s in [d3, 'window.__BM_DATA__='+json.dumps(blob).replace('</','<\\/')+';',
    pathlib.Path('shim.js').read_text(), (src/'core.js').read_text(), (src/'charts.js').read_text()])
html = re.sub(r'<script src="core.js"></script>\s*<script src="charts.js"></script>', lambda m: scripts, html)
head = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Brand Momentum Index · Lane Crawford Home & Lifestyle</title><style>'+css+'</style></head><body>')
out = pathlib.Path('index.html'); out.write_text(head + html + '</body></html>')
print(out.stat().st_size, 'core.js' in html and 'src="core.js"' in html)
