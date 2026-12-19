#!/usr/bin/env python3
import json, sys, math
from datetime import date
from functools import lru_cache
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import forecast_v030 as F, forecast_v050 as V
PR2024 = {'민주연합': 26.69, '조국혁신당': 24.25, '국민의미래': 36.67, '개혁신당': 3.61}
OTHER2024 = 100 - sum(PR2024.values())


def alloc(sh, seats=46):
    ok = sh >= 3.0; e = np.where(ok, sh, 0.0); q = e / e.sum(1, keepdims=True) * seats
    base = np.floor(q); rem = q - base; left = (seats - base.sum(1)).astype(int)
    order = np.argsort(-rem, axis=1)
    for i in range(sh.shape[1]):
        add = (left > i); base[np.arange(len(sh)), order[:, i]] += add
    return base


def main():
    cfg = F.load_json('config/forecast_v050.json'); s = F.sigmas(cfg)
    change, c_agg, _ = V.frame_change(cfg, cfg['frame_inputs']['aggregator']['wording_classes_main'])
    days = (date.fromisoformat(cfg['target_election_date']) - date.fromisoformat(max(p['fieldwork_end'] for p in c_agg['polls_used']))).days
    comp, _ = V.composite(cfg)
    sim = V.CompositeSimulator(F.read_baseline(ROOT / 'data/baseline_2024.csv'), cfg['draws'], cfg['seed'], F.REGIONAL_SCOPE_MEMBERS, comp)
    w_scope = {}
    for r in sim.rows: w_scope[r['scope']] = w_scope.get(r['scope'], 0) + 1
    nat_change = sum(change[k] * v for k, v in w_scope.items()) / sum(w_scope.values())
    A = json.loads((ROOT / 'outputs/alpha_identification.json').read_text(encoding='utf-8'))['combined']
    grid = np.array(A['grid']); out = {'national_frame_change_logit': round(nat_change, 4), 'pr_rule': 'parallel, 46 seats, 3% threshold, largest remainder; Dem-bloc split 민주:조국 at 2024 ratio', 'scenarios': {}}
    d0 = PR2024['민주연합'] + PR2024['조국혁신당']; c0 = PR2024['국민의미래']; two = d0 + c0; z0 = math.log(d0 / c0); rj = PR2024['조국혁신당'] / d0

    @lru_cache(maxsize=None)
    def district_result(alpha):
        sn = F.sigma_national(alpha, days, s)
        return sn, sim.run(alpha, change, sn, s['region'], s['district'])

    def run(alphas, weights, rj=rj, ref=PR2024['개혁신당']):
        acc = {k: [] for k in ('dem_d', 'con_d', 'oth_d', 'dem_pr', 'jk_pr', 'con_pr', 'ref_pr')}; ww = []
        for a, wi in zip(alphas, weights):
            sn, r = district_result(float(a))
            p = 1 / (1 + np.exp(-(z0 + a * nat_change + sn * sim.zn)))
            sh = np.column_stack([two * p * (1 - rj), two * p * rj, two * (1 - p), np.full_like(p, ref)])
            al = alloc(sh)
            for k, v in zip(acc, (r['dem_seats'], r['con_seats'], r['other_seats'], al[:, 0], al[:, 1], al[:, 2], al[:, 3])): acc[k].append(v)
            ww.append(np.full(len(p), wi))
        X = {k: np.concatenate(v) for k, v in acc.items()}; w = np.concatenate(ww); w /= w.sum()
        m = lambda v: float(v.mean()) if len(alphas) == 1 else round(float((v * w).sum()), 10)
        def q(v, ps=(.1, .5, .9)):
            o = np.argsort(v); c = np.cumsum(w[o]); return [int(v[o][np.searchsorted(c, p)]) for p in ps]
        dem = X['dem_d'] + X['dem_pr']; bloc = dem + X['jk_pr']; con = X['con_d'] + X['con_pr']
        return {'district': {'민주': m(X['dem_d']), '국민의힘': m(X['con_d']), '기타': m(X['oth_d'])},
                'pr': {'민주': m(X['dem_pr']), '조국혁신당': m(X['jk_pr']), '국민의힘': m(X['con_pr']), '개혁신당': m(X['ref_pr'])},
                'total_300': {'민주': m(dem), '민주+조국혁신당': m(bloc), '국민의힘': m(con), '기타(지역구 제3후보+개혁신당 비례)': m(X['oth_d'] + X['ref_pr'])},
                'p10_p50_p90': {'민주': q(dem), '민주+조국혁신당': q(bloc), '국민의힘': q(con)},
                'p_district_majority_128': {'민주': round(float(w[X['dem_d'] >= 128].sum()), 3), '국민의힘': round(float(w[X['con_d'] >= 128].sum()), 3)},
                'district_p10_p90': {'민주': q(X['dem_d'], (.1, .9)), '국민의힘': q(X['con_d'], (.1, .9))},
                'p_majority_151': {'민주 단독': round(float(w[dem >= 151].sum()), 3), '민주+조국혁신당': round(float(w[bloc >= 151].sum()), 3), '국민의힘 단독': round(float(w[con >= 151].sum()), 3)}}
    for name, key in (('posterior_all_three', 'weights_all_three'), ('posterior_excluding_presidential_pair', 'weights_all_three_excluding_presidential_pair')):
        w = np.array(A[key]); keep = (w > 1e-4) & (grid >= 0); out['scenarios'][name] = run(grid[keep], w[keep])
    for a in (0.0, 0.2, 0.53, 0.75, 1.0):
        out['scenarios'][f'alpha_{a:g}'] = run([a], [1.0])
    ag = [round(x, 2) for x in np.arange(0, 1.5001, 0.05)]
    out['by_alpha'] = {'alpha': ag, 'rows': [], 'district_ids': [d['district_id'] for d in sim.eligible], 'dem_win_prob': []}
    for a in ag:
        out['by_alpha']['rows'].append(run([a], [1.0]))
        _, result = district_result(a)
        out['by_alpha']['dem_win_prob'].append(result['dem_win_prob'].tolist())
    J = json.loads((ROOT / 'outputs/jk_support.json').read_text(encoding='utf-8'))
    keys = ('total_300', 'pr', 'p10_p50_p90', 'p_majority_151')
    jk = {k: (rj if k == 'fixed_2024' else v['ratio'], v) for k, v in J['scenarios'].items()}
    rf = {k: (PR2024['개혁신당'] if k == 'fixed_2024' else v['share_pct'], v) for k, v in J['reform']['scenarios'].items()}
    out['pr_sensitivity'] = {'source': 'outputs/jk_support.json', 'jk': {k: {'ratio': v['ratio'], 'label': v['label']} for k, (_, v) in jk.items()},
                             'ref': {k: {'share_pct': v['share_pct'], 'label': v['label']} for k, (_, v) in rf.items()}, 'grid': {}}
    wa = np.array(A['weights_all_three']); keep = (wa > 1e-4) & (grid >= 0)
    for kj, (vj, _) in jk.items():
        for kr, (vr, _) in rf.items():
            r = run(grid[keep], wa[keep], vj, vr)
            out['pr_sensitivity']['grid'][f'{kj}|{kr}'] = {'posterior_all_three': {x: r[x] for x in keys},
                                                         'by_alpha': [{x: r[x] for x in keys} for r in (run([a], [1.0], vj, vr) for a in ag)]}
    (ROOT / 'outputs/seats_300.json').write_text(json.dumps(out, ensure_ascii=False) + '\n', encoding='utf-8')
    for k, v in out['scenarios'].items():
        print(k, v['total_300'], v['pr'], v['p10_p50_p90'], v['p_majority_151'])
    for k, v in out['pr_sensitivity']['grid'].items():
        print('pr', k, v['posterior_all_three']['pr'], v['posterior_all_three']['p_majority_151'])
    print(out['national_frame_change_logit'])


if __name__ == '__main__':
    main()
