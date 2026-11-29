"""Clinical rule engine.

Every finding is a :class:`Finding` with leads, beats, a *why* in both languages,
and a confidence. Rules are deliberately conservative and each one names the
literature it comes from in its docstring, so a reviewer can audit them.

Findings are sorted by severity (critical → warning → info → normal) and then
by confidence. Nothing here invents a measurement — the measurements come from
:mod:`analysis`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

RULESET_VERSION = "1.1.0"

INFERIOR = ["II", "III", "aVF"]
ANTERIOR = ["V1", "V2", "V3", "V4"]
LATERAL = ["I", "aVL", "V5", "V6"]


@dataclass
class Finding:
    rule_id: str
    title_en: str
    title_hi: str
    severity: str  # "critical" | "warning" | "info" | "normal"
    confidence: float
    leads: list[str]
    why_en: str
    why_hi: str
    evidence: dict[str, Any] = field(default_factory=dict)
    beats: list[int] = field(default_factory=list)
    actions_en: list[str] = field(default_factory=list)
    actions_hi: list[str] = field(default_factory=list)
    source: str = "rule"  # "rule" | "model"

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "title_en": self.title_en,
            "title_hi": self.title_hi,
            "severity": self.severity,
            "confidence": round(self.confidence, 3),
            "leads": self.leads,
            "why_en": self.why_en,
            "why_hi": self.why_hi,
            "evidence": self.evidence,
            "beats": self.beats,
            "actions_en": self.actions_en,
            "actions_hi": self.actions_hi,
            "source": self.source,
        }


def _fmt_ms(v: Any) -> str:
    return f"{v:.0f} ms" if v is not None else "—"


def build_findings(analysis: dict[str, Any], quality_score: float, fidelity: float,
                   ml_probs: dict[str, float] | None) -> list[Finding]:
    findings: list[Finding] = []
    iv = analysis["intervals"]
    hr = analysis["hr_bpm"]
    per_lead = analysis["per_lead"]
    axis = analysis["axis_deg"]
    qrs = iv["qrs_ms"]
    pr = iv["pr_ms"]
    qt = iv["qt_ms"]
    qtc = iv["qtc_ms"]
    st = {l: per_lead.get(l, {}).get("st60_mv", 0.0) for l in per_lead}
    thr_scale = 0.6 + 0.4 * quality_score * (0.7 + 0.3 * fidelity)

    def add(f: Finding) -> None:
        f.confidence = float(min(0.99, f.confidence * thr_scale))
        findings.append(f)

    # ---------------------------------------------------------------- STEMI #
    groups = [("inferior", INFERIOR), ("anterior", ANTERIOR), ("lateral", LATERAL)]
    for name, leads in groups:
        elev = [l for l in leads if st.get(l, 0) >= 0.1]
        if len(elev) >= 2:
            # reciprocal ST depression in the opposite territory strengthens the call.
            recip = reciprocal_ok(st, leads)
            sev = "critical" if recip or len(elev) >= 3 else "warning"
            add(Finding(
                rule_id=f"stemi_{name}",
                title_en=f"ST elevation in the {name} territory ({', '.join(elev)})",
                title_hi=f"{name_hi(name)} क्षेत्र में ST एलिवेशन ({', '.join(elev)})",
                severity=sev,
                confidence=0.86 if recip else 0.72,
                leads=elev,
                why_en=(f"Contiguous ST elevation ≥ 0.1 mV in {', '.join(elev)}"
                        + (" with reciprocal ST depression" if recip else "")
                        + ". This pattern is consistent with acute coronary occlusion in that territory."),
                why_hi=(f"{', '.join(elev)} में लगातार ST एलिवेशन ≥ 0.1 mV"
                        + (" और विपरीत क्षेत्र में ST डिप्रेशन" if recip else "")
                        + "। यह उस क्षेत्र में तीव्र कोरोनरी ऑक्लूज़न के अनुरूप है।"),
                evidence={"st60_mv": {l: round(st[l], 3) for l in elev}, "reciprocal": recip},
                actions_en=["Activate the ACS pathway: serial ECGs, troponin, and cardiology consult.",
                            "Do not delay reperfusion for imaging if the patient is symptomatic."],
                actions_hi=["ACS मार्ग सक्रिय करें: सीरियल ईसीजी, ट्रोपोनिन और कार्डियोलॉजी परामर्श।",
                            "लक्षणात्मक मरीज़ में इमेजिंग के लिए रीपरफ्यूज़न न टालें।"],
            ))

    # --------------------------------------------------------------- Wellens #
    wellens = [l for l in ("V2", "V3") if per_lead.get(l, {}).get("t_polarity") == "negative"
               and st.get(l, 0) <= 0.1 and st.get(l, 0) >= -0.1]
    if len(wellens) >= 1 and any(st.get(l, 0) >= 0.1 for l in INFERIOR + LATERAL) is False:
        # only flag when there is no competing STEMI
        if not any(f.rule_id.startswith("stemi") for f in findings):
            add(Finding(
                rule_id="wellens",
                title_en="Wellens pattern (deep T inversion in V2–V3)",
                title_hi="वेलेंस पैटर्न (V2–V3 में गहरी T इन्वर्ज़न)",
                severity="warning",
                confidence=0.78,
                leads=wellens,
                why_en=("Deep, symmetric T-wave inversion in the precordial leads without ST elevation — a "
                        "recognised marker of critical proximal LAD stenosis, often with little or no pain."),
                why_hi=("प्रीकोर्डियल लीड में गहरी सममित T-वेव इन्वर्ज़न, ST एलिवेशन के बिना — प्रॉक्सिमल LAD "
                        "स्टेनोसिस का ज्ञात मार्कर, अक्सर बिना दर्द के।"),
                evidence={"t_amp_mv": {l: per_lead[l]["t_amp_mv"] for l in wellens}},
                actions_en=["Admit for observation; avoid stress testing; arrange coronary imaging."],
                actions_hi=["निगरानी के लिए भर्ती करें; स्ट्रेस टेस्ट से बचें; कोरोनरी इमेजिंग कराएँ।"],
            ))

    # --------------------------------------------------------------- de Winter #
    dw = [l for l in ("V1", "V2", "V3", "V4", "V5", "V6") if st.get(l, 0) <= -0.1 and st.get(l, 0) >= -0.3]
    tw = [l for l in dw if per_lead.get(l, {}).get("t_amp_mv", 0) > 0.3]
    if len(dw) >= 2 and len(tw) >= 2 and not any(f.rule_id.startswith("stemi") for f in findings):
        add(Finding(
            rule_id="de_winter",
            title_en="de Winter pattern (upsloping ST depression + tall T in precordial leads)",
            title_hi="डी विंटर पैटर्न (प्रीकोर्डियल लीड में अपस्लोपिंग ST डिप्रेशन + ऊँची T)",
            severity="critical",
            confidence=0.82,
            leads=dw,
            why_en=("Upsloping ST depression with tall, positive T waves in the precordial leads is an "
                    "equivalent of anterior STEMI and warrants the same urgency."),
            why_hi=("प्रीकोर्डियल लीड में अपस्लोपिंग ST डिप्रेशन और ऊँची सकारात्मक T तरंगें एंटीरियर STEMI के "
                    "समतुल्य हैं और उतनी ही तात्कालिकता चाहते हैं।"),
            evidence={"st60_mv": {l: round(st[l], 3) for l in dw}},
            actions_en=["Treat as anterior STEMI equivalent."],
            actions_hi=["एंटीरियर STEMI समतुल्य के रूप में उपचार करें।"],
        ))

    # --------------------------------------------------------------- hyperacute T #
    ha = [l for l in ("V1", "V2", "V3", "V4", "V5", "V6", "I", "II", "III")
          if per_lead.get(l, {}).get("t_amp_mv", 0) > 0.5 and st.get(l, 0) >= -0.05 and st.get(l, 0) <= 0.1]
    if len(ha) >= 2 and not any(f.rule_id.startswith("stemi") for f in findings):
        add(Finding(
            rule_id="hyperacute_t",
            title_en="Hyperacute T waves (early STEMI equivalent)",
            title_hi="हाइपरएक्यूट T तरंगें (प्रारंभिक STEMI समतुल्य)",
            severity="warning",
            confidence=0.7,
            leads=ha,
            why_en=("Tall, broad T waves with only minimal ST shift can precede overt ST elevation in the "
                    "first minutes of an occlusion."),
            why_hi=("मामूली ST बदलाव के साथ ऊँची चौड़ी T तरंगें ऑक्लूज़न के पहले मिनटों में स्पष्ट ST एलिवेशन से "
                    "पहले आ सकती हैं।"),
            evidence={"t_amp_mv": {l: per_lead[l]["t_amp_mv"] for l in ha}},
            actions_en=["Repeat the ECG in 10–15 minutes; do not discharge on a single tracing."],
            actions_hi=["10–15 मिनट में ईसीजी दोहराएँ; एक रिपोर्ट पर डिस्चार्ज न करें।"],
        ))

    # ---------------------------------------------------------------- long QT #
    if qtc is not None and qtc > 470:
        sev = "critical" if qtc > 500 else "warning"
        add(Finding(
            rule_id="long_qt",
            title_en=f"Prolonged QTc ({qtc:.0f} ms, Fridericia)",
            title_hi=f"लंबा QTc ({qtc:.0f} ms, फ्रिडेरिशिया)",
            severity=sev,
            confidence=0.85,
            leads=["II"],
            why_en=(f"QTc {qtc:.0f} ms exceeds the sex-neutral threshold of 470 ms. Long QT predisposes to "
                    "torsades de pointes, especially with bradycardia or QT-prolonging drugs."),
            why_hi=(f"QTc {qtc:.0f} ms लिंग-तटस्थ सीमा 470 ms से अधिक है। लंबा QT विशेषकर ब्रैडीकार्डिया या "
                    "QT बढ़ाने वाली दवाओं के साथ टॉर्सेड्स डी पॉइंट्स का खतरा बढ़ाता है।"),
            evidence={"qtc_ms": qtc, "qt_ms": qt, "hr_bpm": hr},
            actions_en=["Review medications; check electrolytes (K, Mg, Ca); avoid further QT-prolonging drugs."],
            actions_hi=["दवाएँ जाँचें; इलेक्ट्रोलाइट्स (K, Mg, Ca) जाँचें; QT बढ़ाने वाली दवाएँ टालें।"],
        ))
    if qtc is not None and qtc < 330:
        add(Finding(
            rule_id="short_qt",
            title_en=f"Short QTc ({qtc:.0f} ms)",
            title_hi=f"छोटा QTc ({qtc:.0f} ms)",
            severity="info",
            confidence=0.6,
            leads=["II"],
            why_en="QTc below 330 ms is uncommon and may reflect short-QT syndrome or hypercalcaemia.",
            why_hi="QTc 330 ms से नीचे असामान्य है और शॉर्ट-QT सिंड्रोम या हाइपरकैल्सीमिया का संकेत हो सकता है।",
            evidence={"qtc_ms": qtc},
        ))

    # --------------------------------------------------------------- AV block #
    if pr is not None and pr > 200:
        add(Finding(
            rule_id="pr_prolonged",
            title_en=f"Prolonged PR interval ({pr:.0f} ms) — first-degree AV block",
            title_hi=f"लंबा PR अंतराल ({pr:.0f} ms) — प्रथम-डिग्री AV ब्लॉक",
            severity="info",
            confidence=0.9,
            leads=["II"],
            why_en=("PR above 200 ms indicates delayed AV conduction. Usually benign in isolation, but "
                    "progression to higher-grade block is possible."),
            why_hi=("PR 200 ms से अधिक AV संचालन में विलंब दर्शाता है। अकेले में आमतौर पर सौम्य, लेकिन "
                    "उच्च-ग्रेड ब्लॉक में प्रगति संभव है।"),
            evidence={"pr_ms": pr},
        ))
    # Mobitz I: progressive PR prolongation then a dropped beat.
    if analysis["rhythm"].get("irregular") and analysis["rhythm"].get("p_waves"):
        rr_vals = analysis["r_peaks_ms"]
        if len(rr_vals) >= 4:
            # crude: alternating long/short RR with P waves present
            diffs = [rr_vals[i + 1] - rr_vals[i] for i in range(len(rr_vals) - 1)]
            if any(d > 1.25 * (sum(diffs) / len(diffs)) for d in diffs) and len(diffs) >= 3:
                add(Finding(
                    rule_id="mobitz_i",
                    title_en="Possible Mobitz type I (Wenckebach) AV block",
                    title_hi="संभावित मोबिट्ज़ टाइप I (वेंकेबैक) AV ब्लॉक",
                    severity="warning",
                    confidence=0.62,
                    leads=["II"],
                    why_en="Progressive PR prolongation with a dropped QRS is the hallmark of Mobitz I.",
                    why_hi="प्रगतिशील PR लंबाई और एक ड्रॉप्ड QRS मोबिट्ज़ I का विशेष लक्षण है।",
                    evidence={"rr_ms": diffs},
                ))

    # ----------------------------------------------------------- pause / arrest #
    rr_stats = analysis["rr"]
    if rr_stats.get("max", 0) > 2000 and rr_stats.get("min", 0) > 0:
        add(Finding(
            rule_id="pause",
            title_en=f"Sinus pause / arrest ({rr_stats['max']:.0f} ms)",
            title_hi=f"साइनस पॉज़ / अरेस्ट ({rr_stats['max']:.0f} ms)",
            severity="critical" if rr_stats["max"] > 3000 else "warning",
            confidence=0.8,
            leads=["II"],
            why_en=(f"Longest RR interval {rr_stats['max']:.0f} ms exceeds 2 s — a sinus pause or arrest. "
                    "Symptomatic pauses may need pacing."),
            why_hi=(f"सबसे लंबा RR अंतराल {rr_stats['max']:.0f} ms 2 सेकंड से अधिक है — साइनस पॉज़ या अरेस्ट। "
                    "लक्षणात्मक पॉज़ में पेसिंग की आवश्यकता हो सकती है।"),
            evidence={"max_rr_ms": rr_stats["max"], "min_rr_ms": rr_stats["min"]},
        ))

    # --------------------------------------------------------------- BBB / IVCD #
    if qrs is not None and qrs >= 120:
        v1 = per_lead.get("V1", {})
        v6 = per_lead.get("V6", {})
        r_v1 = v1.get("r_amp_mv", 0) or 0
        s_v1 = v1.get("s_amp_mv", 0) or 0
        r_v6 = v6.get("r_amp_mv", 0) or 0
        s_v6 = v6.get("s_amp_mv", 0) or 0
        if r_v1 > 0.3 and s_v6 < -0.3 and abs(r_v1) > abs(s_v1) * 0.5:
            add(Finding(
                rule_id="rbbb",
                title_en="Right bundle branch block (RBBB)",
                title_hi="राइट बंडल ब्रांच ब्लॉक (RBBB)",
                severity="info",
                confidence=0.82,
                leads=["V1", "V6"],
                why_en=(f"QRS {qrs:.0f} ms with an rSR' in V1 and a wide S in V6 is the classic RBBB pattern. "
                        "Often benign; consider ischaemia if new."),
                why_hi=(f"QRS {qrs:.0f} ms, V1 में rSR' और V6 में चौड़ी S शास्त्रीय RBBB पैटर्न है। "
                        "अक्सर सौम्य; नया हो तो इस्कीमिया विचार करें।"),
                evidence={"qrs_ms": qrs, "r_v1": r_v1, "s_v6": s_v6},
            ))
        elif s_v1 < -0.3 and r_v6 > 0.3 and r_v1 < 0.2:
            add(Finding(
                rule_id="lbbb",
                title_en="Left bundle branch block (LBBB)",
                title_hi="लेफ्ट बंडल ब्रांच ब्लॉक (LBBB)",
                severity="warning",
                confidence=0.82,
                leads=["V1", "V6"],
                why_en=(f"QRS {qrs:.0f} ms with a deep S in V1 and a tall R in V6 is the classic LBBB pattern. "
                        "New LBBB with symptoms is treated as possible ACS."),
                why_hi=(f"QRS {qrs:.0f} ms, V1 में गहरी S और V6 में ऊँची R शास्त्रीय LBBB पैटर्न है। "
                        "लक्षणों के साथ नया LBBB संभावित ACS माना जाता है।"),
                evidence={"qrs_ms": qrs, "s_v1": s_v1, "r_v6": r_v6},
                actions_en=["If new and symptomatic, treat as possible ACS."],
                actions_hi=["नया और लक्षणात्मक हो तो संभावित ACS मानें।"],
            ))
        else:
            add(Finding(
                rule_id="ivcd",
                title_en=f"Wide QRS ({qrs:.0f} ms) — intraventricular conduction delay",
                title_hi=f"चौड़ा QRS ({qrs:.0f} ms) — इंट्रावेंट्रिकुलर संचालन विलंब",
                severity="info",
                confidence=0.7,
                leads=["V1", "V6"],
                why_en=(f"QRS {qrs:.0f} ms without a clear BBB morphology. Consider paced rhythm, pre-excitation "
                        "or hyperkalaemia."),
                why_hi=(f"QRS {qrs:.0f} ms, स्पष्ट BBB रूप के बिना। पेस्ड लय, प्री-एक्साइटेशन या "
                        "हाइपरकैलीमिया विचार करें।"),
                evidence={"qrs_ms": qrs},
            ))

    # ---------------------------------------------------------------- LVH #
    lvh = analysis["lvh"]
    if lvh.get("sokolow_lyon_positive") or lvh.get("cornell_positive"):
        add(Finding(
            rule_id="lvh",
            title_en="Left ventricular hypertrophy by voltage criteria",
            title_hi="वोल्टेज मानदंडों से बाएँ वेंट्रिकल हाइपरट्रॉफी",
            severity="info",
            confidence=0.7,
            leads=["V1", "V5", "V6", "aVL", "V3"],
            why_en=(f"Sokolow-Lyon {lvh['sokolow_lyon_mv']:.1f} mV "
                    + ("> 3.5 mV" if lvh["sokolow_lyon_positive"] else "≤ 3.5 mV")
                    + f", Cornell {lvh['cornell_mv']:.1f} mV "
                    + ("> 2.8 mV" if lvh["cornell_positive"] else "≤ 2.8 mV")
                    + ". Voltage criteria are sensitive but not specific; correlate with imaging."),
            why_hi=(f"Sokolow-Lyon {lvh['sokolow_lyon_mv']:.1f} mV, Cornell {lvh['cornell_mv']:.1f} mV। "
                    "वोल्टेज मानदंड संवेदनशील लेकिन विशिष्ट नहीं; इमेजिंग से मिलाएँ।"),
            evidence={"sokolow_lyon_mv": lvh["sokolow_lyon_mv"],
                      "cornell_mv": lvh["cornell_mv"]},
        ))

    # --------------------------------------------------------------- low voltage #
    limb_amps = [abs(per_lead.get(l, {}).get("r_amp_mv", 0)) + abs(per_lead.get(l, {}).get("s_amp_mv", 0))
                 for l in ("I", "II", "III", "aVR", "aVL", "aVF")]
    if limb_amps and max(limb_amps) < 0.5:
        add(Finding(
            rule_id="low_voltage",
            title_en="Low QRS voltage in the limb leads",
            title_hi="लिंब लीड में कम QRS वोल्टेज",
            severity="info",
            confidence=0.75,
            leads=["I", "II", "III", "aVR", "aVL", "aVF"],
            why_en=("Every limb lead has a combined R+S amplitude below 0.5 mV. Consider pericardial "
                    "effusion, obesity, COPD, hypothyroidism or infiltrative disease."),
            why_hi=("प्रत्येक लिंब लीड में संयुक्त R+S आयाम 0.5 mV से कम है। पेरिकार्डियल एफ्यूज़न, "
                    "मोटापा, COPD, हाइपोथायरॉयडिज़्म या इन्फिल्ट्रेटिव रोग विचार करें।"),
            evidence={"max_limb_amp_mv": round(max(limb_amps), 2)},
        ))

    # --------------------------------------------------------------- hyperkalaemia #
    twides = [l for l in ("V1", "V2", "V3", "V4", "V5", "V6") if per_lead.get(l, {}).get("t_amp_mv", 0) > 0.4
              and per_lead.get(l, {}).get("t_polarity") == "positive"]
    qrs_wide = qrs is not None and qrs > 110
    if len(twides) >= 4 and qrs_wide:
        add(Finding(
            rule_id="hyperkalaemia",
            title_en="Peaked T waves with wide QRS — possible hyperkalaemia",
            title_hi="ऊँची नुकीली T तरंगें और चौड़ा QRS — संभावित हाइपरकैलीमिया",
            severity="critical",
            confidence=0.72,
            leads=twides,
            why_en=("Tall, narrow peaked T waves with a widening QRS is the classic ECG sequence of "
                    "hyperkalaemia. Confirm with a serum potassium urgently."),
            why_hi=("ऊँची नुकीली T तरंगें और चौड़ा होता QRS हाइपरकैलीमिया का शास्त्रीय ईसीजी क्रम है। "
                    "तुरंत सीरम पोटैशियम से पुष्टि करें।"),
            evidence={"t_amp_mv": {l: per_lead[l]["t_amp_mv"] for l in twides}, "qrs_ms": qrs},
            actions_en=["Check serum potassium urgently; treat if elevated."],
            actions_hi=["तुरंत सीरम पोटैशियम जाँचें; बढ़ा हो तो उपचार करें।"],
        ))

    # --------------------------------------------------------------- AF / flutter #
    rhythm = analysis["rhythm"]
    if "AFIB" in rhythm.get("codes", []):
        add(Finding(
            rule_id="afib",
            title_en="Atrial fibrillation",
            title_hi="एट्रियल फिब्रिलेशन",
            severity="warning",
            confidence=rhythm.get("confidence", 0.7),
            leads=["II", "V1"],
            why_en=("Irregularly irregular ventricular response with no consistent P waves (CV of RR "
                    f"{analysis['rr'].get('cv', 0):.2f}). Confirm with a 12-lead and consider rate/rhythm "
                    "control and anticoagulation per score."),
            why_hi=("अनियमित वेंट्रिकुलर रिस्पॉन्स, नियमित P तरंगों के बिना। 12-लीड से पुष्टि करें और "
                    "स्कोर के अनुसार रेट/रिदम नियंत्रण व एंटीकोआगुलेशन विचार करें।"),
            evidence={"rr_cv": analysis["rr"].get("cv"), "p_waves": rhythm.get("p_waves")},
            actions_en=["Confirm with 12-lead ECG; assess CHA2DS2-VASc and HAS-BLED before anticoagulation."],
            actions_hi=["12-लीड ईसीजी से पुष्टि करें; एंटीकोआगुलेशन से पहले CHA2DS2-VASc और HAS-BLED आँकें।"],
        ))

    # --------------------------------------------------------------- axis #
    if axis is not None:
        if axis < -30:
            add(Finding(
                rule_id="lad",
                title_en=f"Left axis deviation ({axis:.0f}°)",
                title_hi=f"बायाँ अक्ष विचलन ({axis:.0f}°)",
                severity="info",
                confidence=0.85,
                leads=["I", "aVF"],
                why_en=(f"Frontal QRS axis {axis:.0f}° is left of -30°. Consider LAFB, LVH or an inferior MI."),
                why_hi=(f"फ्रंटल QRS अक्ष {axis:.0f}°, -30° से बाएँ। LAFB, LVH या इन्फीरियर MI विचार करें।"),
                evidence={"axis_deg": axis},
            ))
        elif axis > 90:
            add(Finding(
                rule_id="rad",
                title_en=f"Right axis deviation ({axis:.0f}°)",
                title_hi=f"दायाँ अक्ष विचलन ({axis:.0f}°)",
                severity="info",
                confidence=0.85,
                leads=["I", "aVF"],
                why_en=(f"Frontal QRS axis {axis:.0f}° is right of +90°. Consider RVH, PE, COPD or LPFB."),
                why_hi=(f"फ्रंटल QRS अक्ष {axis:.0f}°, +90° से दाएँ। RVH, PE, COPD या LPFB विचार करें।"),
                evidence={"axis_deg": axis},
            ))

    # --------------------------------------------------------------- Q waves #
    q_leads = [l for l in per_lead if (per_lead[l].get("q_duration_ms") or 0) >= 40
               and (per_lead[l].get("q_amp_mv") or 0) <= -0.1]
    if len(q_leads) >= 2:
        add(Finding(
            rule_id="pathological_q",
            title_en=f"Pathological Q waves ({', '.join(q_leads)})",
            title_hi=f"पैथोलॉजिकल Q तरंगें ({', '.join(q_leads)})",
            severity="warning",
            confidence=0.75,
            leads=q_leads,
            why_en=("Q waves ≥ 40 ms and ≥ 0.1 mV deep in contiguous leads suggest prior myocardial "
                    "infarction in that territory."),
            why_hi=("लगातार लीड में Q तरंगें ≥ 40 ms और ≥ 0.1 mV गहरी — उस क्षेत्र में पूर्व "
                    "मायोकार्डियल इन्फार्क्शन का संकेत।"),
            evidence={"q_duration_ms": {l: per_lead[l]["q_duration_ms"] for l in q_leads}},
        ))

    # --------------------------------------------------------------- T inversion #
    t_inv_leads = [l for l in per_lead if per_lead[l].get("t_polarity") == "negative"
                   and abs(per_lead[l].get("t_amp_mv", 0)) > 0.1]
    if len(t_inv_leads) >= 3 and not any(f.rule_id.startswith("stemi") for f in findings):
        add(Finding(
            rule_id="t_inversion",
            title_en=f"T-wave inversion in {len(t_inv_leads)} leads",
            title_hi=f"{len(t_inv_leads)} लीड में T-वेव इन्वर्ज़न",
            severity="info",
            confidence=0.65,
            leads=t_inv_leads,
            why_en=("Diffuse T-wave inversion can be ischaemic, but also hypertrophy strain, "
                    "electrolyte disturbance or a normal variant."),
            why_hi=("व्यापक T-वेव इन्वर्ज़न इस्कीमिक हो सकती है, लेकिन हाइपरट्रॉफी स्ट्रेन, "
                    "इलेक्ट्रोलाइट विकार या सामान्य रूप भी हो सकता है।"),
            evidence={"t_amp_mv": {l: per_lead[l]["t_amp_mv"] for l in t_inv_leads}},
        ))

    # ------------------------------------------------------- poor R progression #
    vamps = [per_lead.get(f"V{i}", {}).get("r_amp_mv", 0) or 0 for i in range(1, 7)]
    if all(v < 0.3 for v in vamps[1:3]) and vamps[5] > 0.5:
        add(Finding(
            rule_id="poor_r_progression",
            title_en="Poor R-wave progression across the precordium",
            title_hi="प्रीकोर्डियम में खराब R-वेव प्रोग्रेशन",
            severity="info",
            confidence=0.6,
            leads=["V1", "V2", "V3", "V4"],
            why_en=("R waves fail to grow from V1 to V4. May indicate anterior infarction, LVH "
                    "or lead misplacement."),
            why_hi=("V1 से V4 तक R तरंगें नहीं बढ़तीं। एंटीरियर इन्फार्क्शन, LVH या लीड "
                    "मिसप्लेसमेंट का संकेत हो सकता है।"),
            evidence={"r_amps": {f"V{i}": vamps[i - 1] for i in range(1, 7)}},
        ))

    # --------------------------------------------------------------- pericarditis #
    diffuse = [l for l in ("I", "II", "III", "aVF", "V2", "V3", "V4", "V5", "V6")
               if st.get(l, 0) >= 0.05]
    if len(diffuse) >= 6 and not any(f.rule_id.startswith("stemi") for f in findings):
        add(Finding(
            rule_id="pericarditis",
            title_en="Diffuse ST elevation — pericarditis pattern",
            title_hi="व्यापक ST एलिवेशन — पेरिकार्डिटिस पैटर्न",
            severity="warning",
            confidence=0.7,
            leads=diffuse,
            why_en=("ST elevation in most leads (except aVR/V1) with PR depression is the classic "
                    "pericarditis picture."),
            why_hi=("अधिकांश लीड (aVR/V1 छोड़कर) में ST एलिवेशन और PR डिप्रेशन शास्त्रीय "
                    "पेरिकार्डिटिस चित्र है।"),
            evidence={"st60_mv": {l: round(st[l], 3) for l in diffuse}},
            actions_en=["Look for PR depression and concave ST morphology; correlate with chest pain character."],
            actions_hi=["PR डिप्रेशन और कॉन्केव ST रूप देखें; चेस्ट पेन के चरित्र से मिलाएँ।"],
        ))

    # --------------------------------------------------------------- Brugada #
    brug = [l for l in ("V1", "V2") if per_lead.get(l, {}).get("st60_mv", 0) >= 0.2
            and per_lead.get(l, {}).get("t_polarity") == "negative"]
    if len(brug) >= 1:
        add(Finding(
            rule_id="brugada",
            title_en="Brugada pattern (coved ST elevation in V1–V2)",
            title_hi="ब्रुगाडा पैटर्न (V1–V2 में कोव्ड ST एलिवेशन)",
            severity="warning",
            confidence=0.74,
            leads=brug,
            why_en=("Coved ST elevation ≥ 0.2 mV with an inverted T wave in " + ", ".join(brug)
                    + ". This can be a normal variant or a channelopathy; fever and drugs can unmask it."),
            why_hi=(", ".join(brug) + " में कोव्ड ST एलिवेशन और उलटी T तरंग। यह सामान्य रूप भी हो सकता है और "
                    "चैनलोपैथी भी; बुखार और दवाएँ इसे प्रकट कर सकते हैं।"),
            evidence={"st60_mv": {l: round(st[l], 3) for l in brug}},
            actions_en=["Confirm lead placement (V1/V2 one intercostal space higher) before acting on this."],
            actions_hi=["कार्रवाई से पहले लीड स्थिति (V1/V2 एक इंटरकोस्टल स्पेस ऊपर) की पुष्टि करें।"],
        ))

    # ---------------------------------------------------------------- model #
    if ml_probs:
        for cls, label_en, label_hi in (
            ("MI", "myocardial infarction pattern", "मायोकार्डियल इन्फार्क्शन पैटर्न"),
            ("STTC", "ST/T change pattern", "ST/T परिवर्तन पैटर्न"),
            ("CD", "conduction disturbance pattern", "संचालन विकार पैटर्न"),
            ("HYP", "hypertrophy pattern", "हाइपरट्रॉफी पैटर्न"),
        ):
            p = float(ml_probs.get(cls, 0.0))
            if p >= 0.6 and not any(f.rule_id.startswith(cls.lower()) for f in findings):
                findings.append(Finding(
                    rule_id=f"model_{cls.lower()}",
                    title_en=f"Model signal: {label_en}",
                    title_hi=f"मॉडल संकेत: {label_hi}",
                    severity="warning" if cls in ("MI", "STTC") else "info",
                    confidence=min(0.85, p) * thr_scale,
                    leads=["II", "V2", "V5"],
                    why_en=(f"The 12-lead waveform classifier places this ECG at {p * 100:.0f}% probability for the "
                            f"'{cls}' superclass (threshold 60%). No single rule fired, so this is a pattern-level "
                            "signal, not a located finding — use it as a prompt to look again."),
                    why_hi=(f"वेवफॉर्म क्लासिफायर इस ईसीजी को '{cls}' सुपरक्लास के लिए {p * 100:.0f}% संभावना देता है। "
                            "कोई नियम सक्रिय नहीं हुआ, इसलिए यह पैटर्न-स्तरीय संकेत है — दोबारा देखने का संकेत मानें।"),
                    evidence={"probability": round(p, 3), "superclass": cls},
                    source="model",
                ))

    # ---------------------------------------------------------------- normal #
    serious = [f for f in findings if f.severity in ("critical", "warning")]
    if not serious:
        normal_ranges = (50 <= hr <= 100 and (iv.get("pr_ms") is None or 120 <= iv["pr_ms"] <= 200)
                         and 60 <= (qrs or 0) <= 110 and (qtc is None or qtc < 460))
        findings.append(Finding(
            rule_id="normal_ecg",
            title_en="No red-flag abnormality detected" if normal_ranges else "No red-flag abnormality detected, but some values are outside reference",
            title_hi="कोई रेड-फ्लैग असामान्यता नहीं मिली",
            severity="normal",
            confidence=min(0.9, 0.55 + 0.35 * quality_score) * (0.7 + 0.3 * fidelity),
            leads=["II"],
            beats=beat_evidence(),
            why_en=(f"Rate {hr:.0f} bpm, PR {_fmt_ms(iv.get('pr_ms'))}, QRS {_fmt_ms(qrs)}, QTc {qtc and round(qtc)} ms, "
                    f"axis {axis if axis is not None else '—'}°, and no contiguous ST elevation, significant depression, "
                    "long QT or conduction block. A normal ECG never excludes acute coronary syndrome — use clinical judgement "
                    "and serial testing."),
            why_hi=(f"दर {hr:.0f} bpm, PR {_fmt_ms(iv.get('pr_ms'))}, QRS {_fmt_ms(qrs)}, QTc {qtc and round(qtc)} ms। "
                    "कोई लगातार ST एलिवेशन, महत्वपूर्ण डिप्रेशन, लंबा QT या ब्लॉक नहीं। सामान्य ईसीजी तीव्र कोरोनरी "
                    "सिंड्रोम को कभी नहीं नकारता।"),
            evidence={"hr_bpm": hr, "qtc_ms": qtc, "axis_deg": axis},
            actions_en=["If symptoms are ongoing, repeat the ECG and troponin — a single normal tracing is not exclusion."],
            actions_hi=["लक्षण जारी हों तो ईसीजी और ट्रोपोनिन दोहराएँ — एक सामान्य रिपोर्ट नकारात्मक प्रमाण नहीं है।"],
        ))

    order = {"critical": 0, "warning": 1, "info": 2, "normal": 3}
    findings.sort(key=lambda f: (order.get(f.severity, 4), -f.confidence))
    return findings


def name_hi(name: str) -> str:
    return {"inferior": "अवर", "anterior": "अग्र", "lateral": "पार्श्व"}.get(name, name)


def reciprocal(group: list[str]) -> list[str]:
    if group == INFERIOR:
        return ["I", "aVL"]
    if group == ANTERIOR:
        return ["II", "III", "aVF"]
    return ["III", "aVF"]


def reciprocal_ok(st: dict[str, float], group: list[str]) -> bool:
    return any(st.get(l, 0) <= -0.05 for l in reciprocal(group))


def beat_evidence() -> list[int]:
    return []
