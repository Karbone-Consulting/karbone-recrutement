"""Construction d'un profil structuré à partir du texte d'un CV."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

# Alias → libellé canonique (compétences IT / data / conseil / finance).
SKILL_ALIASES: dict[str, str] = {
    "python": "Python",
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "sql": "SQL",
    "nosql": "NoSQL",
    "excel": "Excel",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "qlik": "Qlik",
    "sas": "SAS",
    "r ": "R",
    "spark": "Spark",
    "hadoop": "Hadoop",
    "kafka": "Kafka",
    "airflow": "Airflow",
    "dbt": "dbt",
    "snowflake": "Snowflake",
    "databricks": "Databricks",
    "azure": "Azure",
    "aws": "AWS",
    "gcp": "GCP",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "git": "Git",
    "jira": "Jira",
    "confluence": "Confluence",
    "agile": "Agile",
    "scrum": "Scrum",
    "kanban": "Kanban",
    "sa fe": "SAFe",
    "safe": "SAFe",
    "bpmn": "BPMN",
    "uml": "UML",
    "rest": "REST",
    "graphql": "GraphQL",
    "api": "API",
    "etl": "ETL",
    "elt": "ELT",
    "data warehouse": "Data warehouse",
    "datawarehouse": "Data warehouse",
    "data lake": "Data lake",
    "datalake": "Data lake",
    "machine learning": "Machine learning",
    "deep learning": "Deep learning",
    "nlp": "NLP",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "scikit": "scikit-learn",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
    "c#": "C#",
    "c++": "C++",
    "vba": "VBA",
    "power automate": "Power Automate",
    "power apps": "Power Apps",
    "sharepoint": "SharePoint",
    "salesforce": "Salesforce",
    "sap": "SAP",
    "oracle": "Oracle",
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "linux": "Linux",
    "bash": "Bash",
    "html": "HTML",
    "css": "CSS",
    "react": "React",
    "angular": "Angular",
    "vue": "Vue",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "dotnet": ".NET",
    ".net": ".NET",
    "spring": "Spring",
    "business objects": "Business Objects",
    "alteryx": "Alteryx",
    "ssis": "SSIS",
    "ssrs": "SSRS",
    "ssas": "SSAS",
    "dataiku": "Dataiku",
    "talend": "Talend",
    "informatica": "Informatica",
    "control-m": "Control-M",
    "ansible": "Ansible",
    "terraform": "Terraform",
    "ci/cd": "CI/CD",
    "devops": "DevOps",
    "cybersécurité": "Cybersécurité",
    "cybersecurite": "Cybersécurité",
    "rgpd": "RGPD",
    "gdpr": "RGPD",
    "conformité": "Conformité",
    "conformite": "Conformité",
    "kyc": "KYC",
    "aml": "AML",
    "mifid": "MIFID",
    "bâle": "Bâle",
    "bale": "Bâle",
    "ifrs": "IFRS",
    "cash management": "Cash management",
    "trade finance": "Trade finance",
    "core banking": "Core banking",
    "origination": "Origination",
    "front office": "Front office",
    "middle office": "Middle office",
    "back office": "Back office",
    "product owner": "Product owner",
    "product manager": "Product manager",
    "business analyst": "Business analyst",
    "data analyst": "Data analyst",
    "data engineer": "Data engineer",
    "data scientist": "Data scientist",
    "chef de projet": "Chef de projet",
    "moa": "MOA",
    "moe": "MOE",
    "amoa": "AMOA",
    "amoe": "AMOE",
}

# Alias trop courts exclus : « polytechnique » (Institut Polytechnique, Yaoundé, Beijing),
# « ecole centrale » (ECE = École Centrale d'Électronique). X et Centrale ville : ci-dessous.
SCHOOL_ALIASES: dict[str, str] = {
    "ecole polytechnique de palaiseau": "Polytechnique",
    "polytechnique palaiseau": "Polytechnique",
    "centralesupelec": "CentraleSupélec",
    "centrale supelec": "CentraleSupélec",
    "ecole centrale paris": "CentraleSupélec",
    "centrale paris": "CentraleSupélec",
    "ecole centrale de lyon": "Centrale Lyon",
    "ecole centrale lyon": "Centrale Lyon",
    "centrale lyon": "Centrale Lyon",
    "ecole centrale de nantes": "Centrale Nantes",
    "ecole centrale nantes": "Centrale Nantes",
    "centrale nantes": "Centrale Nantes",
    "ecole centrale de lille": "Centrale Lille",
    "ecole centrale lille": "Centrale Lille",
    "centrale lille": "Centrale Lille",
    "ecole centrale de marseille": "Centrale Marseille",
    "ecole centrale marseille": "Centrale Marseille",
    "centrale marseille": "Centrale Marseille",
    "mines paristech": "Mines Paris",
    "mines paris": "Mines Paris",
    "ensmp": "Mines Paris",
    "mines nancy": "Mines Nancy",
    "ensmn": "Mines Nancy",
    "mines saint etienne": "Mines Saint-Étienne",
    "mines saint-etienne": "Mines Saint-Étienne",
    "emse": "Mines Saint-Étienne",
    "ecole des mines": "Mines",
    "ecole des ponts": "Ponts",
    "ponts et chaussees": "Ponts",
    "ponts paristech": "Ponts",
    "enpc": "Ponts",
    "telecom paris": "Télécom Paris",
    "telecom paristech": "Télécom Paris",
    "telecom-paris": "Télécom Paris",
    "enst": "Télécom Paris",
    "telecom sudparis": "Télécom SudParis",
    "imt atlantique": "IMT Atlantique",
    "arts et metiers": "Arts et Métiers",
    "ensam": "Arts et Métiers",
    "ensae": "ENSAE",
    "ensta": "ENSTA",
    "isae supaero": "ISAE-SUPAERO",
    "isae-supaero": "ISAE-SUPAERO",
    "supaero": "ISAE-SUPAERO",
    "grenoble inp": "Grenoble INP",
    "inp grenoble": "Grenoble INP",
    "phelma": "Grenoble INP",
    "ensimag": "Grenoble INP",
    "ense3": "Grenoble INP",
    "enseeiht": "ENSEEIHT",
    "toulouse inp": "ENSEEIHT",
    "insa lyon": "INSA Lyon",
    "universite de technologie de troyes": "UTT",
    "utt": "UTT",
    "enac": "ENAC",
    "paris dauphine": "Dauphine",
    "paris-dauphine": "Dauphine",
    "dauphine": "Dauphine",
    "hec": "HEC",
    "essec": "ESSEC",
    "escp": "ESCP",
    "audencia": "Audencia",
    "grenoble ecole de management": "GEM",
    "gem": "GEM",
    "edhec": "EDHEC",
    "neoma": "NEOMA",
    "kedge": "Kedge",
    "skema": "SKEMA",
    "emlyon": "emlyon",
    "sciences po": "Sciences Po",
    "insa": "INSA",
}

PREPA_HINTS: tuple[str, ...] = (
    "classe preparatoire",
    "classes preparatoires",
    "classes preparatoires aux grandes ecoles",
    "preparatory classes",
    "preparatory class",
    "cpge",
    "prepa scientifique",
    "prepa mpsi",
    "prepa pcsi",
    "prepa ptsi",
    "mpsi",
    "pcsi",
    "ptsi",
    "prepa mp",
    "prepa pc",
    "prepa psi",
    "prepa pt",
    "maths sup",
    "maths spe",
    "maths-sup",
    "maths-spe",
    "mathematiques superieures",
    "mathematiques speciales",
    "concours centrale",
    "concours mines",
    "concours commun",
    "ccinp",
    "filiere mp",
    "filiere pc",
    "filiere psi",
    "filiere pt",
    "mp*",
    "pc*",
    "psi*",
)

# Grandes écoles d'ingénieurs quasi exclusivement post-CPGE (la prépa est le parcours type).
POST_PREPA_SCHOOLS: frozenset[str] = frozenset(
    {
        "Polytechnique",
        "CentraleSupélec",
        "Centrale",
        "Centrale Lyon",
        "Centrale Nantes",
        "Centrale Lille",
        "Centrale Marseille",
        "Mines",
        "Mines Paris",
        "Mines Nancy",
        "Mines Saint-Étienne",
        "Ponts",
        "Télécom Paris",
        "Télécom SudParis",
        "IMT Atlantique",
        "Arts et Métiers",
        "ENSAE",
        "ENSTA",
        "ISAE-SUPAERO",
        "Grenoble INP",
        "ENSEEIHT",
    }
)

TITLE_PATTERNS: list[tuple[str, str]] = [
    (r"business analyst", "Business analyst"),
    (r"data analyst", "Data analyst"),
    (r"data engineer", "Data engineer"),
    (r"data scientist", "Data scientist"),
    (r"product owner", "Product owner"),
    (r"product manager", "Product manager"),
    (r"chef de projet", "Chef de projet"),
    (r"chef de mission", "Chef de mission"),
    (r"consultant", "Consultant"),
    (r"ing[ée]nieur", "Ingénieur"),
    (r"d[ée]veloppeur", "Développeur"),
    (r"architect", "Architecte"),
    (r"architecte", "Architecte"),
    (r"scrum master", "Scrum master"),
    (r"tech lead", "Tech lead"),
    (r"lead developer", "Lead developer"),
    (r"moa", "MOA"),
    (r"amoa", "AMOA"),
    (r"moe", "MOE"),
    (r"responsable", "Responsable"),
    (r"manager", "Manager"),
]

LANGUAGE_PATTERNS: list[tuple[str, str]] = [
    (r"\bfran[cç]ais\b", "Français"),
    (r"\benglish\b|\banglais\b", "Anglais"),
    (r"\bespagnol\b|\bspanish\b", "Espagnol"),
    (r"\ballemand\b|\bgerman\b", "Allemand"),
    (r"\bitalien\b", "Italien"),
    (r"\bportugais\b", "Portugais"),
    (r"\barabe\b", "Arabe"),
    (r"\bchinois\b|\bmandarin\b", "Chinois"),
]

YEARS_EXPLICIT = re.compile(
    r"(\d{1,2})\s*(?:ans?|années?|years?)\s*(?:d['’ ]?exp[ée]rience)?",
    re.IGNORECASE,
)
YEAR_TOKEN = re.compile(r"\b(19|20)\d{2}\b")


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    # Mn = accents combinants ; Sk = accents espacés (t´el´ecom dans certains PDF).
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) not in {"Mn", "Sk"})
    return stripped.lower()


def _extract_skills(norm: str) -> list[str]:
    found: dict[str, str] = {}
    for alias, canonical in sorted(SKILL_ALIASES.items(), key=lambda x: -len(x[0])):
        needle = normalize(alias).strip()
        if len(needle) < 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", norm):
            found[canonical] = canonical
    return sorted(found.values())


_X_RE = re.compile(
    r"(?<![a-z0-9])ecole polytechnique(?! de (?!palaiseau))",
)
_CNAM_RE = re.compile(r"conservatoire national des arts et metiers|(?<![a-z0-9])cnam(?![a-z0-9])")
_ENSAM_RE = re.compile(
    r"(?<![a-z0-9])ensam(?![a-z0-9])"
    r"|arts et metiers paris ?tech"
    r"|ecole nationale superieure des? arts et metiers"
)
_INSA_LYON_RE = re.compile(r"insa.{0,80}lyon|lyon.{0,80}insa")


def _extract_schools(norm: str) -> list[str]:
    found: dict[str, str] = {}
    for alias, canonical in sorted(SCHOOL_ALIASES.items(), key=lambda x: -len(x[0])):
        needle = normalize(alias).strip()
        if len(needle) < 2:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", norm):
            found[canonical] = canonical
    if _X_RE.search(norm):
        found["Polytechnique"] = "Polytechnique"
    if "INSA" in found and _INSA_LYON_RE.search(norm):
        found["INSA Lyon"] = "INSA Lyon"
    if "Arts et Métiers" in found and _CNAM_RE.search(norm) and not _ENSAM_RE.search(norm):
        del found["Arts et Métiers"]
    return sorted(found.values())


def _extract_prepa(norm: str) -> bool:
    if re.search(r"(?<![a-z0-9])prepa(?![a-z0-9])", norm):
        return True
    for hint in PREPA_HINTS:
        needle = normalize(hint)
        if len(needle) < 3:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", norm):
            return True
    return False


def implied_prepa(schools: list[str] | None) -> bool:
    names = set(schools or [])
    return bool(names & POST_PREPA_SCHOOLS)


def _extract_titles(norm: str) -> list[str]:
    found: list[str] = []
    for pattern, label in TITLE_PATTERNS:
        if re.search(pattern, norm, flags=re.IGNORECASE) and label not in found:
            found.append(label)
    return found


def _extract_languages(norm: str) -> list[str]:
    found: list[str] = []
    for pattern, label in LANGUAGE_PATTERNS:
        if re.search(pattern, norm, flags=re.IGNORECASE) and label not in found:
            found.append(label)
    return found


def _extract_years(text: str) -> int | None:
    explicit = [int(m.group(1)) for m in YEARS_EXPLICIT.finditer(text) if 0 < int(m.group(1)) < 45]
    if explicit:
        return max(explicit)
    years = sorted({int(m.group(0)) for m in YEAR_TOKEN.finditer(text)})
    if len(years) >= 2:
        span = years[-1] - years[0]
        if 0 < span < 45:
            return span
    return None


def build_profile(
    *,
    filename: str,
    path: str,
    text: str,
    scanned: bool,
    char_count: int,
    page_count: int,
    source: str = "manual",
) -> dict:
    norm = normalize(text)
    schools = _extract_schools(norm)
    return {
        "filename": filename,
        "path": path,
        "source": source,
        "scanned": scanned,
        "char_count": char_count,
        "page_count": page_count,
        "skills": _extract_skills(norm),
        "schools": schools,
        "prepa": _extract_prepa(norm),
        "prepa_implied": implied_prepa(schools),
        "titles": _extract_titles(norm),
        "languages": _extract_languages(norm),
        "years": _extract_years(text),
    }


def aggregate_pool(profiles: list[dict]) -> dict:
    skill_counts: Counter[str] = Counter()
    school_counts: Counter[str] = Counter()
    title_counts: Counter[str] = Counter()
    language_counts: Counter[str] = Counter()
    years_values: list[int] = []
    scanned_count = 0

    for profile in profiles:
        skill_counts.update(profile.get("skills") or [])
        school_counts.update(profile.get("schools") or [])
        title_counts.update(profile.get("titles") or [])
        language_counts.update(profile.get("languages") or [])
        if isinstance(profile.get("years"), int):
            years_values.append(profile["years"])
        if profile.get("scanned"):
            scanned_count += 1

    years_sorted = sorted(years_values)
    median = None
    if years_sorted:
        mid = len(years_sorted) // 2
        median = (
            years_sorted[mid]
            if len(years_sorted) % 2
            else (years_sorted[mid - 1] + years_sorted[mid]) / 2
        )

    return {
        "count": len(profiles),
        "scanned_count": scanned_count,
        "skills": [{"name": name, "count": count} for name, count in skill_counts.most_common()],
        "schools": [{"name": name, "count": count} for name, count in school_counts.most_common()],
        "titles": [{"name": name, "count": count} for name, count in title_counts.most_common()],
        "languages": [
            {"name": name, "count": count} for name, count in language_counts.most_common()
        ],
        "years_min": min(years_values) if years_values else None,
        "years_max": max(years_values) if years_values else None,
        "years_median": median,
    }
