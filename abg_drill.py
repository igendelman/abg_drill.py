# abg_drill.py
import random, math, sys
from dataclasses import dataclass

try:
    from flask import Flask, jsonify, request
except ImportError:
    Flask = None
    jsonify = None
    request = None

# ---------- color ----------
class C:
    R = "\033[31m"   # red
    G = "\033[32m"   # green
    Y = "\033[33m"   # yellow
    B = "\033[34m"   # blue
    M = "\033[35m"
    CY = "\033[36m"
    W = "\033[37m"
    DIM = "\033[2m"
    BOLD = "\033[1m"
    END = "\033[0m"

def clamp(x, lo, hi): return max(lo, min(hi, x))
def rnd(x, sd): return x + random.gauss(0, sd)

# ---------- core ----------
@dataclass
class ABG:
    ph: float
    pco2: float
    po2: float
    hco3: float
    na: float
    cl: float

def henderson(ph=None, pco2=None, hco3=None):
    # pH = 6.1 + log10(HCO3/(0.03*PaCO2))
    if ph is None:
        return 6.1 + math.log10(hco3 / (0.03 * pco2))
    if hco3 is None:
        return (0.03 * pco2) * (10 ** (ph - 6.1))
    if pco2 is None:
        return hco3 / (0.03 * (10 ** (ph - 6.1)))
    raise ValueError("Provide exactly two of ph,pco2,hco3")

def anion_gap(na, cl, hco3):
    return na - (cl + hco3)

def delta_ratio(ag, hco3, ag_norm=12, hco3_norm=24):
    # ΔAG/ΔHCO3; used to screen for additional metabolic processes in AGMA
    d_ag = ag - ag_norm
    d_hco3 = hco3_norm - hco3
    if d_hco3 <= 0:
        return None
    return d_ag / d_hco3

def delta_interpretation(dr):
    # common teaching cutoffs
    if dr is None:
        return "n/a"
    if dr < 0.8:
        return "suggests concurrent NAGMA"
    if dr <= 2.0:
        return "isolated AGMA likely"
    return "suggests concurrent metabolic alkalosis"

def gen_electrolytes_for_ag(hco3, target_ag):
    # pick Na in a reasonable range, compute Cl from AG equation
    # retry until Cl is physiologic
    for _ in range(1000):
        na = round(clamp(rnd(random.uniform(135, 145), 1.5), 130, 150))
        cl = na - hco3 - target_ag
        if 80 <= cl <= 120:
            return float(na), float(round(cl))
    # fallback: clamp Cl and recompute Na
    cl = float(clamp(round(na - hco3 - target_ag), 80, 120))
    na = float(round(cl + hco3 + target_ag))
    return na, cl

def gen_electrolytes_normalish(hco3):
    # generates normal AG electrolytes consistent with HCO3
    target_ag = round(clamp(rnd(10, 1), 7, 13))
    return gen_electrolytes_for_ag(hco3, target_ag)

# ---------- compensation rules ----------
def winters(hco3): return 1.5 * hco3 + 8
def exp_pco2_met_alk(hco3): return 0.7 * (hco3 - 24) + 40

def exp_hco3_resp_acid(pco2, chronic):
    d = (pco2 - 40) / 10.0
    return 24 + (3.5 if chronic else 1.0) * d

def exp_hco3_resp_alk(pco2, chronic):
    d = (40 - pco2) / 10.0
    return 24 - (4.5 if chronic else 2.0) * d

# ---------- generate scenarios ----------
SCENARIOS = [
    "normal",
    "metabolic_acidosis_ag",
    "metabolic_acidosis_nag",
    "metabolic_alkalosis",
    "resp_acidosis_acute",
    "resp_acidosis_chronic",
    "resp_alkalosis_acute",
    "resp_alkalosis_chronic",
]

def generate_abg():
    scen = random.choice(SCENARIOS)

    if scen == "normal":
        pco2 = rnd(40, 2)
        hco3 = rnd(24, 1)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen.startswith("metabolic_acidosis"):
        hco3 = clamp(rnd(random.uniform(6, 20), 1), 5, 22)
        exp = winters(hco3)
        pco2 = clamp(rnd(exp, 2), 10, 60)  # allow slight resp mismatch
        ph = henderson(pco2=pco2, hco3=hco3)

        # electrolytes consistent with scenario
        if scen.endswith("_ag"):
            target_ag = round(clamp(rnd(random.uniform(16, 30), 2), 14, 35))
        else:
            target_ag = round(clamp(rnd(10, 1), 7, 13))
        na, cl = gen_electrolytes_for_ag(hco3, target_ag)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen == "metabolic_alkalosis":
        hco3 = clamp(rnd(random.uniform(28, 44), 1.5), 26, 50)
        exp = exp_pco2_met_alk(hco3)
        pco2 = clamp(rnd(exp, 3), 25, 80)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen == "resp_acidosis_acute":
        pco2 = clamp(rnd(random.uniform(50, 90), 3), 45, 110)
        hco3 = clamp(rnd(exp_hco3_resp_acid(pco2, chronic=False), 1), 20, 35)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen == "resp_acidosis_chronic":
        pco2 = clamp(rnd(random.uniform(50, 90), 3), 45, 110)
        hco3 = clamp(rnd(exp_hco3_resp_acid(pco2, chronic=True), 1.5), 24, 45)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen == "resp_alkalosis_acute":
        pco2 = clamp(rnd(random.uniform(15, 33), 2), 10, 35)
        hco3 = clamp(rnd(exp_hco3_resp_alk(pco2, chronic=False), 1), 12, 24)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    elif scen == "resp_alkalosis_chronic":
        pco2 = clamp(rnd(random.uniform(15, 33), 2), 10, 35)
        hco3 = clamp(rnd(exp_hco3_resp_alk(pco2, chronic=True), 1.5), 10, 22)
        ph = henderson(pco2=pco2, hco3=hco3)
        na, cl = gen_electrolytes_normalish(hco3)
        po2 = clamp(rnd(random.uniform(70, 110), 8), 45, 140)

    abg = ABG(ph=float(ph), pco2=float(pco2), po2=float(po2), hco3=float(hco3), na=float(na), cl=float(cl))
    # round like real reports
    abg = ABG(
        ph=round(abg.ph, 2),
        pco2=round(abg.pco2),
        po2=round(abg.po2),
        hco3=round(abg.hco3),
        na=round(abg.na),
        cl=round(abg.cl),
    )
    return scen, abg

# ---------- interpretation helpers ----------
def acid_base_state(ph):
    if ph < 7.35: return "acidemia"
    if ph > 7.45: return "alkalemia"
    return "near-normal"

def primary_process(abg: ABG):
    # crude but effective: compare directionality vs normal
    ph, pco2, h = abg.ph, abg.pco2, abg.hco3
    # decide primary by which component explains pH direction more
    if ph < 7.35:
        if pco2 > 45 and h >= 22: return "respiratory acidosis"
        if h < 22: return "metabolic acidosis"
    if ph > 7.45:
        if pco2 < 35 and h <= 26: return "respiratory alkalosis"
        if h > 26: return "metabolic alkalosis"
    # if pH normal-ish, suspect mixed/compensated: pick the most abnormal
    dp = abs(pco2 - 40)
    dh = abs(h - 24)
    return ("respiratory process (mixed/comp)" if dp > dh else "metabolic process (mixed/comp)")

def compensation_check(abg: ABG, primary: str):
    pco2, h = abg.pco2, abg.hco3
    if primary == "metabolic acidosis":
        exp = winters(h); lo, hi = exp - 2, exp + 2
        return ("expected PaCO2", exp, lo, hi, "appropriate" if lo <= pco2 <= hi else "inappropriate (mixed)")
    if primary == "metabolic alkalosis":
        exp = exp_pco2_met_alk(h); lo, hi = exp - 5, exp + 5
        return ("expected PaCO2", exp, lo, hi, "appropriate" if lo <= pco2 <= hi else "inappropriate (mixed)")
    if primary == "respiratory acidosis":
        expA = exp_hco3_resp_acid(pco2, chronic=False)
        expC = exp_hco3_resp_acid(pco2, chronic=True)
        # pick whichever closer
        if abs(h - expA) < abs(h - expC):
            lo, hi = expA - 2, expA + 2
            return ("expected HCO3 (acute)", expA, lo, hi, "appropriate" if lo <= h <= hi else "inappropriate (mixed)")
        lo, hi = expC - 3, expC + 3
        return ("expected HCO3 (chronic)", expC, lo, hi, "appropriate" if lo <= h <= hi else "inappropriate (mixed)")
    if primary == "respiratory alkalosis":
        expA = exp_hco3_resp_alk(pco2, chronic=False)
        expC = exp_hco3_resp_alk(pco2, chronic=True)
        if abs(h - expA) < abs(h - expC):
            lo, hi = expA - 2, expA + 2
            return ("expected HCO3 (acute)", expA, lo, hi, "appropriate" if lo <= h <= hi else "inappropriate (mixed)")
        lo, hi = expC - 3, expC + 3
        return ("expected HCO3 (chronic)", expC, lo, hi, "appropriate" if lo <= h <= hi else "inappropriate (mixed)")
    return ("compensation", None, None, None, "n/a")

def fmt_case(abg: ABG):
    return f"pH={abg.ph}, PaCO2={abg.pco2}, PaO2={abg.po2}, HCO3={abg.hco3}, Na={abg.na}, Cl={abg.cl}"

def abg_to_dict(abg: ABG):
    return {
        "ph": abg.ph,
        "pco2": abg.pco2,
        "po2": abg.po2,
        "hco3": abg.hco3,
        "na": abg.na,
        "cl": abg.cl,
    }

def generate_case_payload():
    scen, abg = generate_abg()
    return {
        "scenario": scen,
        "abg": abg_to_dict(abg),
        "card": card(abg),
        "teaching": {
            "step1": teach_step1(abg),
            "step2": teach_step2(abg),
            "step4": teach_step4(abg),
        },
    }

def grade_case_payload(case_payload, answers):
    abg_data = case_payload.get("abg", {})
    abg = ABG(
        ph=float(abg_data["ph"]),
        pco2=float(abg_data["pco2"]),
        po2=float(abg_data["po2"]),
        hco3=float(abg_data["hco3"]),
        na=float(abg_data["na"]),
        cl=float(abg_data["cl"]),
    )

    true1 = acid_base_state(abg.ph)
    true2 = primary_process(abg)
    label, exp, lo, hi, verdict = compensation_check(abg, true2)
    comp_ok = ("appropriate" in verdict)

    ag = anion_gap(abg.na, abg.cl, abg.hco3)
    is_met_acid = (abg.hco3 < 22)
    dr = delta_ratio(ag, abg.hco3) if ag > 12 else None
    bucket_true = None
    if dr is not None:
        bucket_true = "<0.8" if dr < 0.8 else (">2" if dr > 2.0 else "0.8-2")

    ans1 = str(answers.get("step1", "")).strip().lower()
    ans2 = str(answers.get("step2", "")).strip().lower()
    ans3 = str(answers.get("step3", "")).strip().lower()
    ans4 = str(answers.get("step4", "")).strip().lower()
    ans4b = str(answers.get("step4b", "")).strip().lower()
    ans4c = str(answers.get("step4c", "")).strip().lower()

    score = 0
    step4_score = 0

    ok1 = (ans1 == true1)
    ok2 = (ans2 == true2)
    ok3 = ((ans3 == "y") == comp_ok) if ans3 in {"y", "n"} else False

    score += int(ok1)
    score += int(ok2)
    score += int(ok3)

    ok4 = None
    ok4b = None
    ok4c = None

    if is_met_acid:
        try:
            ag_user = float(ans4)
            ok4 = (abs(ag_user - ag) <= 2)
            step4_score += int(ok4)
        except ValueError:
            ok4 = False

        if ans4b in {"y", "n"}:
            ok4b = ((ans4b == "y") == (ag > 12))
            step4_score += int(ok4b)
        else:
            ok4b = False

        if bucket_true is not None:
            ok4c = (ans4c == bucket_true)
            step4_score += int(ok4c)
        elif ag > 12:
            ok4c = False

        score += step4_score

    return {
        "score": score,
        "answers": {
            "step1": true1,
            "step2": true2,
            "step3": "y" if comp_ok else "n",
            "step4": round(ag, 1) if is_met_acid else None,
            "step4b": "y" if (ag > 12 and is_met_acid) else ("n" if is_met_acid else None),
            "step4c": bucket_true,
        },
        "checks": {
            "step1": ok1,
            "step2": ok2,
            "step3": ok3,
            "step4": ok4,
            "step4b": ok4b,
            "step4c": ok4c,
        },
        "compensation": {
            "label": label,
            "expected": round(exp, 1) if exp is not None else None,
            "low": round(lo, 1) if lo is not None else None,
            "high": round(hi, 1) if hi is not None else None,
            "verdict": verdict,
        },
        "anion_gap": {
            "value": round(ag, 1),
            "elevated": ag > 12,
            "delta_ratio": round(dr, 2) if dr is not None else None,
            "delta_interpretation": delta_interpretation(dr) if dr is not None else None,
            "applies": is_met_acid,
        },
        "teaching": {
            "step1": teach_step1(abg),
            "step2": teach_step2(abg),
            "step3": teach_step3(abg, true2),
            "step4": teach_step4(abg),
        },
    }

def create_app():
    if Flask is None:
        raise RuntimeError("Flask is not installed. Install flask to serve abg_drill.py as a web API.")

    app = Flask(__name__)

    @app.get("/api/abg/health")
    def api_health():
        return jsonify({"ok": True})

    @app.get("/api/abg/new")
    def api_new_case():
        return jsonify(generate_case_payload())

    @app.post("/api/abg/grade")
    def api_grade_case():
        payload = request.get_json(silent=True) or {}
        case_payload = payload.get("case") or {}
        answers = payload.get("answers") or {}
        return jsonify(grade_case_payload(case_payload, answers))

    return app

def teach_step1(abg: ABG):
    state = acid_base_state(abg.ph)
    return (
        f"Step 1 (pH): classify acidemia/alkalemia.\n"
        f"- Rule: pH < 7.35 = acidemia; 7.35–7.45 = near-normal; > 7.45 = alkalemia.\n"
        f"- This case: pH {abg.ph} → {state}.\n"
        f"- Next: whichever direction the pH is (acid vs alk), decide which variable (PaCO2 vs HCO3) is primarily driving it."
    )

def teach_step2(abg: ABG):
    # explain using directionality relative to normals
    ph = abg.ph
    pco2 = abg.pco2
    h = abg.hco3
    lines = [
        "Step 2 (primary process): pick metabolic vs respiratory.",
        "- Normal anchors: PaCO2 ~40 (35–45), HCO3 ~24 (22–26).",
        f"- This case values: pH {ph}, PaCO2 {pco2}, HCO3 {h}.",
    ]

    if ph < 7.35:
        lines.append("- pH shows acidemia. Primary cause is either ↑PaCO2 (resp acidosis) or ↓HCO3 (met acidosis).")
        if h < 22 and pco2 <= 45:
            lines.append(f"- HCO3 is low ({h}) with PaCO2 not high ({pco2}) → metabolic acidosis likely primary.")
        elif pco2 > 45 and h >= 22:
            lines.append(f"- PaCO2 is high ({pco2}) with HCO3 not low ({h}) → respiratory acidosis likely primary.")
        else:
            lines.append("- Both PaCO2 and HCO3 could be contributing → suspect mixed process or compensated primary; use compensation check next.")

    elif ph > 7.45:
        lines.append("- pH shows alkalemia. Primary cause is either ↓PaCO2 (resp alkalosis) or ↑HCO3 (met alkalosis).")
        if h > 26 and pco2 >= 35:
            lines.append(f"- HCO3 is high ({h}) with PaCO2 not low ({pco2}) → metabolic alkalosis likely primary.")
        elif pco2 < 35 and h <= 26:
            lines.append(f"- PaCO2 is low ({pco2}) with HCO3 not high ({h}) → respiratory alkalosis likely primary.")
        else:
            lines.append("- Both PaCO2 and HCO3 could be contributing → suspect mixed process or compensated primary; use compensation check next.")

    else:
        lines.append("- pH is near-normal. That usually means either a fully compensated single disorder OR a mixed disorder with offsetting effects.")
        dp = abs(pco2 - 40)
        dh = abs(h - 24)
        if dp > dh:
            lines.append(f"- PaCO2 is farther from normal than HCO3 (|{pco2}-40|={dp:.1f} vs |{h}-24|={dh:.1f}) → respiratory process more prominent.")
        else:
            lines.append(f"- HCO3 is farther from normal than PaCO2 (|{h}-24|={dh:.1f} vs |{pco2}-40|={dp:.1f}) → metabolic process more prominent.")
        lines.append("- Use Step 3 to decide if compensation fits; mismatch = mixed disorder.")

    return "\n".join(lines)

def teach_step3(abg: ABG, primary: str):
    pco2, h = abg.pco2, abg.hco3
    lines = [
        "Step 3 (compensation): check if the non-primary variable is in the expected range.",
        "- Compensation moves the other variable in the direction that pushes pH toward normal, but it does NOT overcorrect past normal.",
        f"- This case: PaCO2 {pco2}, HCO3 {h}.",
        f"- Using primary: {primary}.",
    ]

    label, exp, lo, hi, verdict = compensation_check(abg, primary)
    if exp is None:
        lines.append("- Compensation rule not applied for this primary label (likely mixed/unclear).")
        lines.append("- Strategy: pick the most plausible primary from Step 2, then compare expected vs observed.")
        return "\n".join(lines)

    lines.append(f"- Calculate {label}: expected ≈ {exp:.1f} (acceptable range {lo:.1f}–{hi:.1f}).")

    if primary == "metabolic acidosis":
        lines.append(f"  Winter's formula: expected PaCO2 = 1.5*HCO3 + 8 ±2 = 1.5*{h} + 8 ±2.")
        lines.append(f"  Observed PaCO2 = {pco2}.")
    elif primary == "metabolic alkalosis":
        lines.append(f"  Expected PaCO2 ≈ 0.7*(HCO3-24)+40 (±5). Here: 0.7*({h}-24)+40.")
        lines.append(f"  Observed PaCO2 = {pco2}.")
    elif primary == "respiratory acidosis":
        lines.append("  Expected HCO3 rises with PaCO2. Acute: +1 per 10; Chronic: +3–4 per 10.")
        lines.append(f"  Observed HCO3 = {h} for PaCO2 {pco2}.")
    elif primary == "respiratory alkalosis":
        lines.append("  Expected HCO3 falls with PaCO2. Acute: -2 per 10; Chronic: -4–5 per 10.")
        lines.append(f"  Observed HCO3 = {h} for PaCO2 {pco2}.")

    if "appropriate" in verdict:
        lines.append(f"- Interpretation: {verdict}. That supports a single primary disorder with expected compensation.")
    else:
        lines.append(f"- Interpretation: {verdict}. Mismatch suggests an additional (mixed) acid-base disorder.")

    return "\n".join(lines)

def teach_step4(abg: ABG):
    ag = anion_gap(abg.na, abg.cl, abg.hco3)
    lines = [
        "Step 4 (anion gap + delta ratio): used when HCO3 is low (metabolic acidosis).",
        "- Anion gap (AG) = Na - (Cl + HCO3). Normal ~8–12 (lab-dependent).",
        f"- This case: Na {abg.na}, Cl {abg.cl}, HCO3 {abg.hco3} → AG = {abg.na} - ({abg.cl} + {abg.hco3}) = {ag:.1f}.",
    ]

    if ag <= 12:
        lines.append("- AG is normal → non-anion-gap metabolic acidosis (NAGMA) pattern.")
        lines.append("- Usual next thought bucket: GI bicarb loss vs RTA vs dilutional, etc (clinical context).")
        return "\n".join(lines)

    lines.append("- AG is elevated → anion-gap metabolic acidosis (AGMA) pattern.")
    dr = delta_ratio(ag, abg.hco3)
    if dr is not None:
        lines.append("- Delta ratio = (AG-12) / (24-HCO3).")
        lines.append(f"  Here: ({ag:.1f}-12) / (24-{abg.hco3}) = {dr:.2f}.")
        lines.append(f"- Delta ratio interpretation: {delta_interpretation(dr)}.")
        lines.append("  Buckets: <0.8 suggests concurrent NAGMA; 0.8–2 suggests isolated AGMA; >2 suggests concurrent metabolic alkalosis.")
    else:
        lines.append("- Delta ratio not meaningful if HCO3 is not below normal.")
    return "\n".join(lines)

# ---------- UI ----------
def card(abg: ABG):
    def ph_col(ph):
        if ph < 7.35: return C.R
        if ph > 7.45: return C.G
        return C.Y
    def pco2_col(x):
        if x > 45: return C.R
        if x < 35: return C.G
        return C.Y
    def po2_col(x):
        if x < 60: return C.R
        if x < 80: return C.Y
        return C.G
    def hco3_col(x):
        if x < 22: return C.R
        if x > 26: return C.G
        return C.Y

    def elec_col(x, lo, hi):
        if x < lo: return C.R
        if x > hi: return C.R
        return C.Y

    ag = round(anion_gap(abg.na, abg.cl, abg.hco3))
    def ag_col(a):
        if a > 12: return C.R
        return C.Y

    return (
        f"{C.BOLD}ABG:{C.END} "
        f"{ph_col(abg.ph)}{abg.ph}{C.END} / "
        f"{pco2_col(abg.pco2)}{abg.pco2}{C.END} / "
        f"{po2_col(abg.po2)}{abg.po2}{C.END} / "
        f"{hco3_col(abg.hco3)}{abg.hco3}{C.END}"
        f"\n"
        f"Electrolytes: "
        f"Na {elec_col(abg.na, 135, 145)}{abg.na}{C.END} | "
        f"Cl {elec_col(abg.cl, 98, 106)}{abg.cl}{C.END} | "
        f"AG {ag_col(ag)}{ag}{C.END}"
        f"\n"
        f"Key (ref): pH 7.35–7.45 | PaCO2 35–45 | PaO2 80–100 | HCO3 22–26 | Na 135–145 | Cl 98–106 | AG 8–12"
    )

def prompt(msg):
    return input(f"{C.CY}{msg}{C.END} ").strip().lower()

def ask_with_help(msg, help_fn):
    while True:
        ans = prompt(msg)
        if ans == "?":
            print("\n" + C.DIM + help_fn() + C.END + "\n")
            continue
        return ans

def drill(n=10):
    score = 0
    for i in range(1, n+1):
        _, abg = generate_abg()
        print("\n" + "-"*70)
        print(f"{C.BOLD}Case {i}/{n}{C.END}   {card(abg)}")

        # Step 1
        ans1 = ask_with_help(
            "Step 1: pH state? (acidemia / alkalemia / near-normal) [?: help]",
            lambda: teach_step1(abg),
        )
        true1 = acid_base_state(abg.ph)

        # Step 2
        ans2 = ask_with_help(
            "Step 2: primary? (metabolic acidosis / metabolic alkalosis / respiratory acidosis / respiratory alkalosis) [?: help]",
            lambda: teach_step2(abg),
        )
        true2 = primary_process(abg)

        # Step 3
        label, exp, lo, hi, verdict = compensation_check(abg, true2)
        ans3 = ask_with_help(
            "Step 3: compensation appropriate? (y/n) [?: help]",
            lambda: teach_step3(abg, true2),
        )
        comp_ok = ("appropriate" in verdict)
        ok3 = 1 if ((ans3 == "y") == comp_ok) else 0

        # Step 4: anion gap + delta ratio (only meaningful for metabolic acidosis)
        ag = anion_gap(abg.na, abg.cl, abg.hco3)
        is_met_acid = (abg.hco3 < 22)
        did_step4 = False
        ok4 = 0
        if is_met_acid:
            ans4 = ask_with_help(
                "Step 4: calculate AG (enter number) or 'skip' [?: help]",
                lambda: teach_step4(abg),
            )
            if ans4 != "skip":
                did_step4 = True
                try:
                    ag_user = float(ans4)
                    ok4 += (abs(ag_user - ag) <= 2)
                except ValueError:
                    pass

                ans4b = ask_with_help(
                    "Step 4b: AG elevated? (y/n) [?: help]",
                    lambda: teach_step4(abg),
                )
                ok4 += ((ans4b == "y") == (ag > 12))

                dr = delta_ratio(ag, abg.hco3)
                if ag > 12 and dr is not None:
                    ans4c = ask_with_help(
                        "Step 4c: delta ratio bucket? (<0.8 / 0.8-2 / >2) [?: help]",
                        lambda: teach_step4(abg),
                    )
                    bucket_true = "<0.8" if dr < 0.8 else (">2" if dr > 2.0 else "0.8-2")
                    ok4 += (ans4c == bucket_true)

        # feedback
        ok = 0
        ok += (ans1 == true1)
        ok += (ans2 == true2)
        ok += ok3
        # Step 4 contributes up to 3 points when attempted
        if is_met_acid and did_step4:
            ok += ok4
        score += ok

        print(f"\n{C.BOLD}Stepwise key{C.END}")
        print(f"1) pH: {C.B}{true1}{C.END}")
        print(f"2) Primary: {C.M}{true2}{C.END}")
        if exp is not None:
            print(f"3) Compensation: {label} ≈ {round(exp,1)} (range {round(lo,1)}–{round(hi,1)}) → "
                  f"{(C.G if 'appropriate' in verdict else C.R)}{verdict}{C.END}")
            print(f"   (Teaching label: {'appropriate' if comp_ok else 'inappropriate/mixed'})")
        else:
            print(f"3) Compensation: {C.DIM}n/a{C.END}")
        print(f"{C.DIM}Tip: compensation never normalizes pH past 7.40–7.45; if it does, think mixed.{C.END}")
        if is_met_acid:
            ag_val = round(anion_gap(abg.na, abg.cl, abg.hco3), 1)
            print(f"4) Anion gap: {C.B}{ag_val}{C.END} ({'elevated' if ag_val > 12 else 'normal'})")
            if ag_val > 12:
                dr = delta_ratio(ag_val, abg.hco3)
                if dr is not None:
                    print(f"   Delta ratio: {C.M}{round(dr,2)}{C.END} → {delta_interpretation(dr)}")

    print("\n" + "="*70)
    print(f"{C.BOLD}Score:{C.END} {score} (base max {3*n}; +up to 3 per metabolic acidosis case if you do Step 4)")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        app = create_app()
        port = 8001
        if len(sys.argv) > 2:
            try:
                port = int(sys.argv[2])
            except ValueError:
                pass
        app.run(host="127.0.0.1", port=port)
    else:
        try:
            n = int(input("How many cases? [10]: ").strip() or "10")
        except ValueError:
            n = 10
        drill(n)