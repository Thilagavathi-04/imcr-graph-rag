from __future__ import annotations

import json
import re
from pathlib import Path

from shared.config import settings
from shared.schemas import (
    EntityLabel,
    GraphNode,
    GraphRelationship,
    RelationshipType,
)
from shared.text_utils import (
    canonicalize_entity_name,
    clean_and_validate_drug_name,
    clean_guideline_name,
    expand_clinical_terms,
    extract_condition_from_title,
    is_bibliography_or_reference,
    is_display_fragment,
    is_filler_or_empty,
    is_garbled_text,
    make_stable_id,
    normalize_whitespace,
)
from ingestion_pipeline.step3_normalization import NormalizedPage

_DOSE_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?(?:\s*[-–to]+\s*\d+(?:\.\d+)?)?\s*"
    r"(?:mg|g|gm|mcg|µg|ug|ml|iu|million\s+units?|units?|mEq|mmol|puffs?|drops?)"
    r"(?!\s*/\s*(?:dl|l)\b)"
    r"(?:\s*/\s*(?:kg|day|dose|hr|h|m2|min))*"
    r"(?:\s*(?:od|bd|tds|qid|q\d+h|iv|im|po|sc|sl|prn|stat|infusion|bolus|nebulization|"
    r"once\s+daily|twice\s+daily|thrice\s+daily|daily|hourly|over\s+\d+\s*(?:min|mins|minutes|hr|hrs|hours)|"
    r"for\s+\d+(?:-\d+)?\s*(?:days?|weeks?|months?)))*)\b",
    re.I,
)

_PAREN_ABBR_RE = re.compile(r"([A-Za-z][A-Za-z0-9\s\-]{3,60})\s*\(([A-Z]{2,10}(?:-[A-Z0-9]{1,4})?)\)")

_CARE_LEVEL_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("Primary Care (PHC / Sub-centre)", re.compile(r"\b(primary\s*(?:health\s*)?care|phc|sub[\s-]?cent(?:re|er)|hwc)\b", re.I)),
    ("Secondary Care (CHC / District Hospital)", re.compile(r"\b(secondary\s*care|chc|community\s*health\s*cent(?:re|er)|district\s*hospital|\bdh\b)\b", re.I)),
    ("Tertiary Care (Medical College / Specialist / ICU)", re.compile(r"\b(tertiary\s*care|medical\s*college|apex\s*cent(?:re|er)|specialist\s*cent(?:re|er)|\bicu\b|\bnicu\b|\bpicu\b|pci[\s-]+capable)\b", re.I)),
]

# Essential clinical medicines frequently prescribed in ICMR STWs & AMR guidelines
_KNOWN_DRUGS_RE = re.compile(
    r"\b(amoxicillin(?:[\s/-]*clavulanate)?|ampicillin|azithromycin|ceftriaxone|cefotaxime|cefixime|"
    r"cefuroxime|cefazolin|cefepime|ceftazidime|cephalexin|ciprofloxacin|levofloxacin|moxifloxacin|"
    r"ofloxacin|norfloxacin|doxycycline|minocycline|tigecycline|metronidazole|ornidazole|tinidazole|"
    r"meropenem|imipenem|ertapenem|piperacillin[\s/-]*tazobactam|cefoperazone[\s/-]*sulbactam|"
    r"vancomycin|teicoplanin|linezolid|colistin|polymyxin|gentamicin|amikacin|streptomycin|"
    r"clindamycin|erythromycin|clarithromycin|nitrofurantoin|cotrimoxazole|trimethoprim|"
    r"rifampicin|isoniazid|pyrazinamide|ethambutol|bedaquiline|delamanid|clofazimine|cycloserine|"
    r"fluconazole|voriconazole|itraconazole|posaconazole|caspofungin|micafungin|anidulafungin|"
    r"amphotericin[\s-]*b|acyclovir|valacyclovir|oseltamivir|albendazole|mebendazole|ivermectin|"
    r"artesunate|artemether|lumefantrine|chloroquine|primaquine|"
    r"aspirin|clopidogrel|prasugrel|ticagrelor|heparin|enoxaparin|fondaparinux|warfarin|dabigatran|"
    r"rivaroxaban|apixaban|streptokinase|tenecteplase|alteplase|reteplase|atorvastatin|rosuvastatin|"
    r"amlodipine|nifedipine|cilnidipine|telmisartan|losartan|valsartan|enalapril|ramipril|lisinopril|"
    r"metoprolol|bisoprolol|carvedilol|atenolol|propranolol|labetalol|furosemide|torsemide|"
    r"hydrochlorothiazide|chlorthalidone|spironolactone|eplerenone|digoxin|amiodarone|adenosine|"
    r"nitroglycerin|isosorbide|adrenaline|epinephrine|noradrenaline|norepinephrine|dopamine|dobutamine|"
    r"vasopressin|salbutamol|levosalbutamol|ipratropium|tiotropium|budesonide|fluticasone|formoterol|"
    r"salmeterol|montelukast|theophylline|aminophylline|prednisolone|methylprednisolone|"
    r"hydrocortisone|dexamethasone|betamethasone|"
    r"metformin|glimepiride|gliclazide|glipizide|sitagliptin|vildagliptin|teneligliptin|linagliptin|"
    r"empagliflozin|dapagliflozin|canagliflozin|pioglitazone|insulin|levothyroxine|carbimazole|"
    r"methimazole|propylthiouracil|"
    r"phenytoin|fosphenytoin|levetiracetam|sodium\s+valproate|valproate|carbamazepine|oxcarbazepine|"
    r"phenobarbitone|phenobarbital|lamotrigine|topiramate|lorazepam|midazolam|diazepam|clobazam|"
    r"clonazepam|fluoxetine|sertraline|escitalopram|amitriptyline|nortriptyline|duloxetine|"
    r"venlafaxine|risperidone|olanzapine|quetiapine|haloperidol|aripiprazole|clozapine|lithium|"
    r"paracetamol|acetaminophen|ibuprofen|diclofenac|naproxen|indomethacin|tramadol|morphine|fentanyl|"
    r"omeprazole|pantoprazole|rabeprazole|esomeprazole|ranitidine|famotidine|ondansetron|"
    r"domperidone|metoclopramide|lactulose|ors|oral\s+rehydration\s+salts?|zinc\s+sulphate|zinc|"
    r"oxytocin|misoprostol|carboprost|methylergometrine|tranexamic\s+acid|magnesium\s+sulphate|"
    r"magnesium\s+sulfate|tamsulosin|silodosin|finasteride|dutasteride|sildenafil|"
    r"tamoxifen|letrozole|anastrozole|trastuzumab|cisplatin|carboplatin|oxaliplatin|paclitaxel|"
    r"docetaxel|doxorubicin|cyclophosphamide|5-fluorouracil|capecitabine|gemcitabine|imatinib|"
    r"azacitidine|decitabine|lenalidomide)\b",
    re.I,
)

# Distinct clinical sub-conditions / syndromes recognized inside text & tables
_SUBCONDITION_RE = re.compile(
    r"\b(acute\s+coronary\s+syndrome|st[\s-]+elevation\s+myocardial\s+infarction|"
    r"non[\s-]+st[\s-]+elevation\s+myocardial\s+infarction|unstable\s+angina|cardiogenic\s+shock|"
    r"atrial\s+fibrillation|heart\s+failure|hypertensive\s+emergency|hypertensive\s+urgency|"
    r"infective\s+endocarditis|rheumatic\s+heart\s+disease|acute\s+rheumatic\s+fever|kawasaki\s+disease|"
    r"community[\s-]+acquired\s+pneumonia|hospital[\s-]+acquired\s+pneumonia|"
    r"ventilator[\s-]+associated\s+pneumonia|acute\s+respiratory\s+distress\s+syndrome|"
    r"chronic\s+obstructive\s+pulmonary\s+disease|bronchial\s+asthma|acute\s+severe\s+asthma|"
    r"pulmonary\s+embolism|deep\s+vein\s+thrombosis|pleural\s+effusion|empyema\s+thoracis|"
    r"obstructive\s+sleep\s+apnoea|respiratory\s+failure|"
    r"ischemic\s+stroke|hemorrhagic\s+stroke|transient\s+ischemic\s+attack|status\s+epilepticus|"
    r"bacterial\s+meningitis|tubercular\s+meningitis|viral\s+encephalitis|acute\s+encephalitis\s+syndrome|"
    r"guillain[\s-]+barre\s+syndrome|migraine|vascular\s+dementia|"
    r"diabetic\s+ketoacidosis|hyperosmolar\s+hyperglycemic\s+state|hypoglycemia|"
    r"type\s+1\s+diabetes\s+mellitus|type\s+2\s+diabetes\s+mellitus|gestational\s+diabetes\s+mellitus|"
    r"diabetic\s+nephropathy|diabetic\s+retinopathy|diabetic\s+neuropathy|diabetic\s+foot|"
    r"hypothyroidism|hyperthyroidism|hyponatremia|hyperkalemia|"
    r"acute\s+kidney\s+injury|chronic\s+kidney\s+disease|nephrotic\s+syndrome|glomerulonephritis|"
    r"urinary\s+tract\s+infection|acute\s+pyelonephritis|acute\s+prostatitis|"
    r"benign\s+prostatic\s+hyperplasia|acute\s+urinary\s+retention|urolithiasis|"
    r"acute\s+gastroenteritis|acute\s+cholecystitis|cholangitis|acute\s+pancreatitis|"
    r"acute\s+appendicitis|obstructive\s+jaundice|acute\s+liver\s+failure|hepatic\s+encephalopathy|"
    r"upper\s+gastrointestinal\s+bleeding|spontaneous\s+bacterial\s+peritonitis|"
    r"intra[\s-]+abdominal\s+abscess|febrile\s+neutropenia|septic\s+shock|severe\s+sepsis|"
    r"neonatal\s+sepsis|neonatal\s+jaundice|neonatal\s+hypoglycemia|neonatal\s+seizures|"
    r"severe\s+acute\s+malnutrition|dengue\s+hemorrhagic\s+fever|dengue\s+shock\s+syndrome|"
    r"scrub\s+typhus|enteric\s+fever|typhoid\s+fever|leptospirosis|malaria|"
    r"postpartum\s+haemorrhage|postpartum\s+hemorrhage|preeclampsia|eclampsia|"
    r"ectopic\s+pregnancy|pelvic\s+inflammatory\s+disease|heavy\s+menstrual\s+bleeding|"
    r"iron\s+deficiency\s+anaemia|sickle\s+cell\s+disease|thalassemia|myelodysplastic\s+syndrome|"
    r"acute\s+otitis\s+media|chronic\s+suppurative\s+otitis\s+media|acute\s+rhinosinusitis|"
    r"chronic\s+rhinosinusitis|acute\s+pharyngitis|tonsillitis|epistaxis|"
    r"cellulitis|necrotizing\s+fasciitis|scabies|psoriasis|urticaria|angioedema|"
    r"major\s+depressive\s+disorder|generalized\s+anxiety\s+disorder|alcohol\s+withdrawal|"
    r"breast\s+cancer|ovarian\s+cancer|prostate\s+cancer|endometrial\s+cancer|uterine\s+cancer|"
    r"cervical\s+cancer|lung\s+cancer|oral\s+cancer)\b",
    re.I,
)


def _extract_aliases(text: str) -> list[str]:
    aliases = set(expand_clinical_terms(text))
    for full, abbr in _PAREN_ABBR_RE.findall(text):
        aliases.add(canonicalize_entity_name(full))
        aliases.add(abbr.lower())
    norm = canonicalize_entity_name(text)
    aliases.discard(norm)
    return sorted(a for a in aliases if len(a) >= 2)[:15]


def _split_clauses(item: str) -> list[str]:
    """Split dense clinical lines into clean, complete clinical clauses (rejecting broken fragments)."""
    parts = re.split(r";\s+|\.\s+(?=[A-Z])", item)
    out: list[str] = []
    for p in parts:
        np = normalize_whitespace(p.strip(" .;:-•▪➢►"))
        if len(np) < 6:
            continue
        if is_filler_or_empty(np) or is_display_fragment(np) or is_bibliography_or_reference(np) or is_garbled_text(np):
            continue
        out.append(np)
    return out


def _format_official_guideline_label(page: NormalizedPage) -> str:
    """Ensure Guideline node name always identifies the official ICMR guideline/workflow distinctly."""
    g = clean_guideline_name(page.guideline_name, page.title)
    if g.lower().startswith("icmr "):
        return g
    if "stw" in page.title.lower():
        return f"ICMR STW: {g}"
    return f"{page.title} — {g}"


def _make_node(
    label: EntityLabel,
    name: str,
    page: NormalizedPage,
    description: str = "",
    extra_aliases: list[str] | None = None,
) -> GraphNode | None:
    clean_name = normalize_whitespace(name).strip(" .;:-•▪➢►")
    if is_filler_or_empty(clean_name) or is_garbled_text(clean_name) or is_bibliography_or_reference(clean_name):
        return None
    if label not in (EntityLabel.DOSE, EntityLabel.DRUG, EntityLabel.CARE_LEVEL) and is_display_fragment(clean_name):
        return None

    display_name = clean_name[:140]
    if label not in (EntityLabel.DOSE, EntityLabel.DRUG, EntityLabel.CARE_LEVEL) and is_display_fragment(display_name):
        # Truncating at 140 broke parentheses or ended on a stopword; trim to last word boundary cleanly
        display_name = re.sub(r"\s+\S*$", "", display_name).strip(" ,;:-(")
        if is_display_fragment(display_name):
            return None

    canon = canonicalize_entity_name(display_name)
    if is_filler_or_empty(canon):
        return None

    aliases = _extract_aliases(display_name)
    if extra_aliases:
        for a in extra_aliases:
            ca = canonicalize_entity_name(a)
            if ca and ca != canon and ca not in aliases:
                aliases.append(ca)

    node_id = make_stable_id(label.value.lower(), canon)
    return GraphNode(
        node_id=node_id,
        label=label,
        name=display_name,
        canonical_name=canon,
        description=normalize_whitespace(description or clean_name)[:500],
        aliases=aliases,
        guideline_name=page.guideline_name,
        source_document=page.title,
        source_page=page.page_number,
        source_url=page.source_url,
        extraction_method=page.extraction_method,
        kg_version=settings.kg_version,
    )


def _make_rel(
    source: GraphNode,
    target: GraphNode,
    rel_type: RelationshipType,
    page: NormalizedPage,
    evidence: str = "",
) -> GraphRelationship:
    rel_id = make_stable_id("rel", source.node_id, rel_type.value, target.node_id)
    return GraphRelationship(
        rel_id=rel_id,
        source_id=source.node_id,
        target_id=target.node_id,
        rel_type=rel_type,
        guideline_name=page.guideline_name,
        source_document=page.title,
        source_page=page.page_number,
        source_url=page.source_url,
        evidence_text=normalize_whitespace(evidence)[:300],
        kg_version=settings.kg_version,
    )


def _extract_drugs_and_doses_from_text(
    text: str,
    anchor_node: GraphNode,
    page: NormalizedPage,
    nodes: list[GraphNode],
    rels: list[GraphRelationship],
) -> bool:
    """Extract validated Drug and Dose nodes from a clinical clause or table summary."""
    found_any = False
    dose_matches = [normalize_whitespace(m) for m in _DOSE_PATTERN.findall(text)]
    known_drugs = list(dict.fromkeys(m.group(1) for m in _KNOWN_DRUGS_RE.finditer(text)))

    drug_nodes_in_clause: list[GraphNode] = []

    # 1. Known essential clinical medicines in the clause
    for kd in known_drugs[:4]:
        valid_name = clean_and_validate_drug_name(kd)
        if valid_name:
            dn = _make_node(EntityLabel.DRUG, valid_name, page, description=text)
            if dn:
                nodes.append(dn)
                if anchor_node.label == EntityLabel.CONDITION:
                    rels.append(_make_rel(anchor_node, dn, RelationshipType.TREATED_WITH, page, text))
                drug_nodes_in_clause.append(dn)
                found_any = True

    # 2. If a dose regimen is present but no known drug lexicon match, validate prefix before dose
    if dose_matches and not drug_nodes_in_clause:
        prefix_part = _DOSE_PATTERN.split(text)[0]
        valid_name = clean_and_validate_drug_name(prefix_part)
        if valid_name:
            dn = _make_node(EntityLabel.DRUG, valid_name, page, description=text)
            if dn:
                nodes.append(dn)
                if anchor_node.label == EntityLabel.CONDITION:
                    rels.append(_make_rel(anchor_node, dn, RelationshipType.TREATED_WITH, page, text))
                drug_nodes_in_clause.append(dn)
                found_any = True

    # 3. Attach validated Dose nodes to the primary Drug node in this clause
    if dose_matches and drug_nodes_in_clause:
        primary_drug = drug_nodes_in_clause[0]
        for dm in dose_matches[:3]:
            if len(dm) < 3 or is_garbled_text(dm):
                continue
            dose_label = f"{primary_drug.name}: {dm}"
            dose_node = _make_node(EntityLabel.DOSE, dose_label, page, description=text)
            if dose_node:
                nodes.append(dose_node)
                rels.append(_make_rel(primary_drug, dose_node, RelationshipType.HAS_DOSE, page, text))

    return found_any


def extract_from_page(
    page: NormalizedPage,
    kg_version: str | None = None,
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    ver = kg_version or settings.kg_version
    nodes, rels = _extract_from_page_impl(page)
    for n in nodes:
        n.kg_version = ver
    for r in rels:
        r.kg_version = ver
    return nodes, rels


def _extract_from_page_impl(page: NormalizedPage) -> tuple[list[GraphNode], list[GraphRelationship]]:
    nodes: list[GraphNode] = []
    rels: list[GraphRelationship] = []

    # 1. Distinct Official Guideline node
    official_g_label = _format_official_guideline_label(page)
    g_node = _make_node(
        EntityLabel.GUIDELINE,
        official_g_label,
        page,
        description=f"{page.title} — {page.guideline_name}",
        extra_aliases=[page.guideline_name] if page.guideline_name != official_g_label else None,
    )
    if not g_node:
        return nodes, rels
    nodes.append(g_node)

    # 2. Genuine Condition nodes (NEVER blind 1:1 duplicates of Guideline titles)
    cond_name = extract_condition_from_title(page.guideline_name) or extract_condition_from_title(page.title)
    primary_condition: GraphNode | None = None
    if cond_name:
        primary_condition = _make_node(
            EntityLabel.CONDITION,
            cond_name,
            page,
            description=f"Clinical condition covered by {official_g_label}"
            + (f" (ICD: {', '.join(page.icd_codes)})" if page.icd_codes else ""),
            extra_aliases=page.icd_codes,
        )
        if primary_condition:
            primary_condition.metadata["is_primary_topic"] = True
            nodes.append(primary_condition)
            rels.append(_make_rel(g_node, primary_condition, RelationshipType.COVERS_CONDITION, page, page.guideline_name))

    # Additional distinct clinical sub-conditions / syndromes mentioned on this page
    sub_matches = list(dict.fromkeys(m.group(1) for m in _SUBCONDITION_RE.finditer(page.clean_text)))
    for sub in sub_matches[:6]:
        sub_cond = _make_node(
            EntityLabel.CONDITION,
            sub.title() if sub.isupper() or sub.islower() else sub,
            page,
            description=f"Condition referenced in {official_g_label}",
        )
        if sub_cond:
            if primary_condition is None:
                primary_condition = sub_cond
            nodes.append(sub_cond)
            rels.append(_make_rel(g_node, sub_cond, RelationshipType.COVERS_CONDITION, page, sub))

    # Anchor clinical findings to primary_condition if available, else to g_node (only HAS_RECOMMENDATION)
    anchor = primary_condition or g_node

    # 3. Care levels mentioned on the page
    care_nodes_on_page: list[tuple[re.Pattern[str], GraphNode]] = []
    for level_name, pat in _CARE_LEVEL_RULES:
        if pat.search(page.clean_text):
            cl_node = _make_node(EntityLabel.CARE_LEVEL, level_name, page)
            if cl_node:
                nodes.append(cl_node)
                care_nodes_on_page.append((pat, cl_node))
                if primary_condition is not None:
                    rels.append(
                        _make_rel(primary_condition, cl_node, RelationshipType.MANAGED_AT_CARE_LEVEL, page, level_name)
                    )

    # 4. Section-based clinical entity extraction
    if primary_condition is not None:
        sec_map: dict[str, tuple[EntityLabel, RelationshipType]] = {
            "symptoms": (EntityLabel.SYMPTOM, RelationshipType.HAS_SYMPTOM),
            "investigations": (EntityLabel.INVESTIGATION, RelationshipType.REQUIRES_INVESTIGATION),
            "procedures": (EntityLabel.PROCEDURE, RelationshipType.REQUIRES_PROCEDURE),
            "red_flags": (EntityLabel.RED_FLAG, RelationshipType.HAS_RED_FLAG),
            "referral_criteria": (EntityLabel.REFERRAL_CRITERION, RelationshipType.HAS_REFERRAL_CRITERION),
            "recommendations": (EntityLabel.CLINICAL_RULE, RelationshipType.HAS_RECOMMENDATION),
        }

        for sec_key, (lbl, rtype) in sec_map.items():
            for raw_item in page.sections.get(sec_key, []):
                for clause in _split_clauses(raw_item):
                    ent = _make_node(lbl, clause, page, description=raw_item)
                    if ent:
                        nodes.append(ent)
                        rels.append(_make_rel(primary_condition, ent, rtype, page, raw_item))
                        if lbl == EntityLabel.REFERRAL_CRITERION:
                            for pat, cl_node in care_nodes_on_page:
                                if pat.search(raw_item):
                                    rels.append(
                                        _make_rel(ent, cl_node, RelationshipType.REFERRED_TO_CARE_LEVEL, page, raw_item)
                                    )
                        # Also extract any inline drugs/doses mentioned inside procedures/recommendations
                        _extract_drugs_and_doses_from_text(clause, primary_condition, page, nodes, rels)

    # 5. Drugs, Doses & Clinical Rules from 'drugs' and 'general' sections
    for sec_name in ("drugs", "general"):
        for raw_item in page.sections.get(sec_name, []):
            for clause in _split_clauses(raw_item):
                extracted_drug = _extract_drugs_and_doses_from_text(clause, anchor, page, nodes, rels)
                if not extracted_drug and (sec_name == "drugs" or len(clause) >= 18):
                    ent = _make_node(EntityLabel.CLINICAL_RULE, clause, page, description=raw_item)
                    if ent:
                        nodes.append(ent)
                        rels.append(_make_rel(anchor, ent, RelationshipType.HAS_RECOMMENDATION, page, raw_item))

    # 6. Structured Table Rows
    for row in page.table_rows:
        pairs = row.get("pairs", {})
        cells = row.get("cells", [])
        summary_text = "; ".join(f"{k}: {v}" for k, v in pairs.items() if k and v) if pairs else "; ".join(cells)
        summary_text = normalize_whitespace(summary_text)
        if is_filler_or_empty(summary_text) or is_garbled_text(summary_text):
            continue

        _extract_drugs_and_doses_from_text(summary_text, anchor, page, nodes, rels)

        for clause in _split_clauses(summary_text)[:3]:
            rule_node = _make_node(EntityLabel.CLINICAL_RULE, clause, page, description=summary_text)
            if rule_node:
                nodes.append(rule_node)
                rels.append(_make_rel(anchor, rule_node, RelationshipType.HAS_RECOMMENDATION, page, summary_text))

    # 7. Real Vector Flowchart Box-to-Box LEADS_TO Transitions
    for f_edge in page.flowchart_edges:
        src_txt = f_edge.get("source", "")
        tgt_txt = f_edge.get("target", "")
        src_node = _make_node(EntityLabel.CLINICAL_RULE, src_txt, page, description=f"Flowchart step: {src_txt}")
        tgt_node = _make_node(EntityLabel.CLINICAL_RULE, tgt_txt, page, description=f"Flowchart step: {tgt_txt}")
        if src_node and tgt_node and src_node.node_id != tgt_node.node_id:
            nodes.extend([src_node, tgt_node])
            rels.append(
                _make_rel(
                    src_node,
                    tgt_node,
                    RelationshipType.LEADS_TO,
                    page,
                    f"{src_node.name} -> {tgt_node.name}",
                )
            )
            # Connect flowchart entry points to the page's clinical Condition
            rels.append(_make_rel(anchor, src_node, RelationshipType.HAS_RECOMMENDATION, page, src_txt))

    return nodes, rels


def run_entity_extraction(
    normalized_path: Path | None = None,
    kg_version: str | None = None,
) -> tuple[list[GraphNode], list[GraphRelationship]]:
    norm_file = normalized_path or (settings.extracted_dir / "all_normalized.jsonl")
    all_nodes: list[GraphNode] = []
    all_rels: list[GraphRelationship] = []

    with norm_file.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            page = NormalizedPage(**json.loads(line))
            n_list, r_list = extract_from_page(page, kg_version=kg_version)
            all_nodes.extend(n_list)
            all_rels.extend(r_list)

    print(f"[EntityExtraction] Raw extracted: {len(all_nodes)} nodes, {len(all_rels)} relationships (kg_version={kg_version or settings.kg_version})")
    return all_nodes, all_rels
