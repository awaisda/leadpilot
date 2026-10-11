"""Loads the notebook's own deterministic layer so every generated row is checked by the SAME code the model pipeline uses."""
import json, sys
NB = '/mnt/user-data/uploads/LeadPilot_AI_Colab_v5.ipynb'
def load():
    cells = json.load(open(NB))['cells']
    src = lambda i: ''.join(cells[i]['source'])
    ns = {'__name__': 'nb', 'SEED': 42}
    for i in (4, 6, 8):
        exec(compile(src(i), f'cell{i}', 'exec'), ns)
    c14 = src(14); c14 = c14.split('df_all = build_dataset()')[0]
    exec(compile(c14, 'cell14', 'exec'), ns)
    c18 = src(18); a = c18.index('def extend_gazetteer'); b = c18.index('def parse_frame')
    ns['_s'] = lambda x: '' if x is None or (isinstance(x, float) and x != x) else str(x).strip()
    exec(compile(c18[a:b], 'cell18_extend', 'exec'), ns)
    return ns
if __name__ == '__main__':
    ns = load()
    print('loaded', len(ns), 'names')
    print(ns['extract_monthly_bill']('bijli ka bill 35 hazar aata hai Lahore mein 5kw'), ns['extract_system_size_kw']('5kw'), ns['extract_city']('lahore mein'))
