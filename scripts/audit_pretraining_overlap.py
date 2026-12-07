"""Check whether CellGemma's evaluation datasets appear in its continued-pretraining corpora.

Phase 2 of the audit. Metadata only: CELLxGENE Discover collection/dataset manifests,
Human Cell Atlas (Azul) project lists, and Arc scBaseCount human sample tables (SRX level).
No expression matrices are downloaded. Every fetch is cached under data/ so reruns resume.
Outputs: audit/results/phase2_eval_datasets.csv, phase2_overlap.csv, phase2_cache_stats.json
and docs/figures/phase2_overlap_matrix.png. Run: uv run python scripts/audit_pretraining_overlap.py
"""

import json
import logging
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

import httpx  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
CENSUS_DIR: Path = ROOT_DIR / "data" / "census_manifest"
HCA_DIR: Path = ROOT_DIR / "data" / "hca_manifest"
ARC_DIR: Path = ROOT_DIR / "data" / "arc_manifest"
CACHE_DIR: Path = ROOT_DIR / "data" / "phase2_cache"  # crossref, GEO, HF, figshare
RESULTS_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_PATH: Path = ROOT_DIR / "docs" / "figures" / "phase2_overlap_matrix.png"
CENSUS_COLLECTIONS_URL: str = (
    "https://api.cellxgene.cziscience.com/curation/v1/collections"
)
CENSUS_CHUNK: int = 40  # collection detail records per cached chunk file
HCA_URL: str = "https://service.azul.data.humancellatlas.org/index/projects"
HCA_PAGE_SIZE: int = 50  # Azul rejects size above 50
GCS_BASE: str = (
    "https://storage.googleapis.com/arc-institute-virtual-cell-atlas/scbasecount"
)
# scBaseCount releases: (label, release dir, quantification dir). Human sample tables only (~0.5-3 MB).
SBC_RELEASES: tuple[tuple[str, str, str], ...] = (
    ("scBaseCount 2025-02-25", "2025-02-25", "GeneFull_Ex50pAS"),
    ("scBaseCount 2026-01-12", "2026-01-12", "GeneFull_Ex50pAS"),
)
GEO_URL: str = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi"
CROSSREF_URL: str = "https://api.crossref.org/works/"
NCBI_SLEEP_S: float = 0.5  # stay under NCBI's request rate
HTTP_TIMEOUT_S: float = 60.0
HTTP_RETRIES: int = 3
WORKERS: int = 4
CORPORA: tuple[str, ...] = (
    "CELLxGENE Discover",
    "Human Cell Atlas",
    "scBaseCount 2025-02-25",
    "scBaseCount 2026-01-12",
)
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MATCH_RANK: dict[str, int] = {"none": 0, "possible": 1, "probable": 2, "exact": 3}

# Evaluation datasets. `strong` = regex that implies the same study when found in a collection or
# project name/title. `weak` = list of regex that must ALL hit the combined text (cell line plus
# perturbation words); weak hits are only ever "possible". `dois` are lower-case.
EVAL_DATASETS: list[dict[str, Any]] = [
    {
        "key": "tahoe100m",
        "name": "Tahoe-100M",
        "assay": "Parse GigaLab combinatorial-barcoding scRNA-seq, drug screen, 50 cancer lines",
        "gse": [],
        "dois": ["10.1101/2025.02.20.639398"],
        "other": ["hf:datasets/tahoebio/Tahoe-100M"],
        "strong": r"tahoe",
        "weak": [],
        "note": "Raw reads not in SRA/GEO as far as found; Arc hosts it separately from scBaseCount.",
    },
    {
        "key": "emeraldbay",
        "name": "Tahoe EmeraldBay",
        "assay": "scRNA-seq plus cell-count phenotype, anticancer agents, 52 lines",
        "gse": [],
        "dois": [],
        "other": ["hf:datasets/tahoebio/EmeraldBay"],
        "strong": r"emerald\s?bay",
        "weak": [],
        "note": "No DOI or GEO accession found.",
    },
    {
        "key": "sciplex3",
        "name": "sci-Plex 3 (GSM4150378)",
        "assay": "sci-RNA-seq chemical screen, A549/MCF7/K562",
        "gse": ["GSE139944"],
        "dois": ["10.1126/science.aax6234"],
        "other": [],
        "strong": r"sci-?plex|chemical transcriptomics at single",
        "weak": [],
        "note": "GSE139944 holds four sci-Plex experiments; CellGemma uses SciPlex 3 only.",
    },
    {
        "key": "replogle",
        "name": "Replogle 2022 (K562 GWPS/essential, RPE1)",
        "assay": "10x CRISPRi Perturb-seq",
        "gse": [],
        "bioproject": ["PRJNA831566"],
        "dois": ["10.1016/j.cell.2022.05.013", "10.1101/2021.12.16.473013"],
        "other": ["figshare:20029387"],
        "strong": r"genome-?scale perturb-?seq|genotype-phenotype landscapes",
        "weak": [r"perturb-?seq|crispri", r"k562|rpe-?1"],
        "note": "No GEO series found; BioProject PRJNA831566 found via ENA/SRA (study title matches the paper).",
    },
    {
        "key": "nadig",
        "name": "Nadig 2025 (HepG2, Jurkat; K562/RPE1 reused)",
        "assay": "10x CRISPRi Perturb-seq",
        "gse": ["GSE264667"],
        "dois": ["10.1038/s41588-025-02169-3"],
        "other": [],
        "strong": r"transcriptome-wide (analysis|characterization) of (differential expression|genetic perturbations)",
        "weak": [r"perturb-?seq|crispri", r"hepg2|jurkat"],
        "note": "",
    },
    {
        "key": "norman",
        "name": "Norman 2019",
        "assay": "10x CRISPRa Perturb-seq, K562, single and paired",
        "gse": ["GSE133344"],
        "dois": ["10.1126/science.aax4438", "10.1101/601096"],
        "other": [],
        "strong": r"genetic interaction manifolds",
        "weak": [r"perturb-?seq|crispra", r"k562"],
        "note": "",
    },
    {
        "key": "vcc",
        "name": "Virtual Cell Challenge (Arc, H1 hESC)",
        "assay": "10x CRISPRi Perturb-seq, H1 hESC",
        "gse": [],
        "dois": ["10.1016/j.cell.2025.06.008"],
        "other": ["hf:datasets/arcinstitute/PIE_arc_vcc_25"],
        "strong": r"virtual cell challenge",
        "weak": [r"crispri|perturb", r"\bh1\b|hesc|embryonic stem"],
        "note": "Challenge DOI is the Cell perspective, not a data DOI. Arc-generated data; no GEO accession found.",
    },
    {
        "key": "parse10m",
        "name": "Parse 10M PBMC cytokine",
        "assay": "Parse combinatorial-barcoding scRNA-seq, PBMC x cytokines, multi-donor",
        "gse": [],
        "dois": [],
        "other": ["hf:datasets/arcinstitute/State-Parse-Filtered (derived)"],
        "strong": r"10m pbmc|10 million pbmc|parse.*cytokine.*pbmc",
        "weak": [],
        "note": "Identifier not resolved; vendor dataset, no DOI or GEO accession found.",
    },
    {
        "key": "dong",
        "name": "Dong PBMC cytokine",
        "assay": "scRNA-seq PBMC, single/combinatorial cytokines",
        "gse": [],
        "dois": ["10.1038/s41592-023-02040-5", "10.1101/2022.07.31.502173"],
        "other": [],
        "strong": r"cinema-?ot",
        "weak": [],
        "note": "Source paper is my best guess (CINEMA-OT, Dong et al.); the report text was not available to confirm.",
    },
    {
        "key": "tisch2",
        "name": "TISCH2 clinical cohorts",
        "assay": "scRNA-seq tumor microenvironment, treatment cohorts (many sources)",
        "gse": [],
        "dois": ["10.1093/nar/gkac959"],
        "other": ["http://tisch.compbio.cn/"],
        "strong": r"tisch2?\b",
        "weak": [],
        "note": "Cohort accessions not enumerated here; only the TISCH2 resource itself is checked.",
    },
    {
        "key": "l1000",
        "name": "LINCS L1000 (GSE92742, GSE70138)",
        "assay": "L1000 bulk expression, not single-cell",
        "gse": ["GSE92742", "GSE70138"],
        "dois": ["10.1016/j.cell.2017.10.049"],
        "other": [],
        "strong": r"l1000|\blincs\b",
        "weak": [],
        "note": "Bulk assay; single-cell corpora are not expected to contain it.",
    },
    {
        "key": "replogle_rpe1",
        "name": "Replogle 2022 RPE1 only (subset of the row above)",
        "assay": "10x CRISPRi Perturb-seq, RPE1 essential-gene screen",
        "gse": [],
        "bioproject": ["PRJNA831566"],
        "ena_sample_regex": r"rpe-?1",
        "dois": ["10.1016/j.cell.2022.05.013", "10.1101/2021.12.16.473013"],
        "other": [],
        "strong": r"genome-?scale perturb-?seq|genotype-phenotype landscapes",
        "weak": [r"perturb-?seq|crispri", r"rpe-?1"],
        "note": "SRX subset of PRJNA831566 whose ENA sample_title matches RPE1; the DOI/title tests are shared with the Replogle row.",
    },
    {
        "key": "adamson",
        "name": "Adamson 2016 (K562 CRISPRi, UPR)",
        "assay": "10x/Drop-seq-style Perturb-seq, K562 CRISPRi",
        "gse": ["GSE90546"],
        "dois": ["10.1016/j.cell.2016.11.048"],
        "other": [],
        "strong": r"multiplexed single-cell crispr screening platform",
        "weak": [],
        "note": "Candidate benchmark (not a CellGemma eval set). Used in phase 1b oracle test.",
    },
    {
        "key": "dixit",
        "name": "Dixit 2016 (Perturb-seq, BMDC/K562)",
        "assay": "Drop-seq Perturb-seq, mouse BMDC and K562",
        "gse": ["GSE90063"],
        "dois": ["10.1016/j.cell.2016.11.038"],
        "other": [],
        "strong": r"perturb-seq: dissecting molecular circuits",
        "weak": [],
        "note": "Candidate benchmark. GSE90063 mixes mouse and human samples; scBaseCount human table only covers human SRX.",
    },
    {
        "key": "frangieh",
        "name": "Frangieh 2021 Perturb-CITE-seq (SCP1064)",
        "assay": "Perturb-CITE-seq CRISPR KO, melanoma co-culture",
        "gse": [],
        "acc_text": ["scp1064"],
        "dois": ["10.1038/s41588-021-00779-1"],
        "other": [],
        "strong": r"perturb-?cite-?seq",
        "weak": [],
        "note": "No GEO series: paper (PMC8376399) says processed data on Broad SCP1064, raw data via Broad DUOS (controlled). No SRX list exists, so scBaseCount is title-only.",
    },
    {
        "key": "papalexi",
        "name": "Papalexi 2021 ECCITE-seq",
        "assay": "ECCITE-seq CRISPR + RNA + protein, THP-1/PBMC",
        "gse": ["GSE153056"],
        "dois": ["10.1038/s41588-021-00778-2"],
        "other": [],
        "strong": r"eccite-?seq|inhibitory immune checkpoints with multi-?modal",
        "weak": [],
        "note": "Candidate benchmark.",
    },
    {
        "key": "shifrut",
        "name": "Shifrut 2018 primary T cell CRISPR",
        "assay": "CROP-seq / SLICE in primary human T cells",
        "gse": ["GSE119450"],
        "dois": ["10.1016/j.cell.2018.10.024"],
        "other": [],
        "strong": r"crop-?seq in primary human t cells|genome-wide crispr screens in primary human t cells",
        "weak": [],
        "note": "Candidate benchmark. GSE119450 is the CROP-seq part of the paper.",
    },
]

logger = get_logger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
_client = httpx.Client(timeout=HTTP_TIMEOUT_S, follow_redirects=True)


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def cached_get(
    url: str, path: Path, params: dict[str, str] | None = None, sleep_s: float = 0.0
) -> bytes | None:
    """Fetch url into path once; return bytes, or None if the server refuses (not cached)."""
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    for attempt in range(HTTP_RETRIES):
        try:
            resp = _client.get(url, params=params)
        except httpx.HTTPError as exc:
            log_event(
                logger, "phase2.http", "rejected", url=url, reason=type(exc).__name__
            )
            time.sleep(2 * (attempt + 1))
            continue
        if resp.status_code == 200:
            atomic_write(path, resp.content)
            time.sleep(sleep_s)
            return resp.content
        if resp.status_code in (404, 410):
            return None
        time.sleep(2 * (attempt + 1))
    return None


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", text)


# --- Evaluation-dataset identifier verification ---
def verify_doi(doi: str) -> dict[str, str]:
    raw = cached_get(
        CROSSREF_URL + doi,
        CACHE_DIR / "crossref" / f"{safe_name(doi)}.json",
        sleep_s=0.2,
    )
    if raw is None:
        return {"doi": doi, "status": "UNVERIFIED", "title": ""}
    msg = json.loads(raw)["message"]
    title = re.sub(r"<[^>]+>|\s+", " ", (msg.get("title") or [""])[0]).strip()
    return {"doi": doi, "status": "VERIFIED(fetched)", "title": title}


def fetch_geo(gse: str) -> dict[str, Any]:
    """Series title/PMID plus the SRX accessions of all its samples (from GEO brief text)."""
    series = cached_get(
        GEO_URL,
        CACHE_DIR / "geo" / f"{gse}_series.txt",
        params={"acc": gse, "targ": "self", "form": "text", "view": "brief"},
        sleep_s=NCBI_SLEEP_S,
    )
    samples = cached_get(
        GEO_URL,
        CACHE_DIR / "geo" / f"{gse}_gsm.txt",
        params={"acc": gse, "targ": "gsm", "form": "text", "view": "brief"},
        sleep_s=NCBI_SLEEP_S,
    )
    if series is None:
        return {
            "gse": gse,
            "status": "UNVERIFIED",
            "title": "",
            "pmid": "",
            "srx": set(),
        }
    text = series.decode("utf-8", "replace")
    title = re.search(r"!Series_title = (.*)", text)
    pmid = re.search(r"!Series_pubmed_id = (\d+)", text)
    srx = (
        set(re.findall(r"term=([SED]RX\d+)", samples.decode("utf-8", "replace")))
        if samples
        else set()
    )
    return {
        "gse": gse,
        "status": "VERIFIED(fetched)",
        "title": title.group(1).strip() if title else "",
        "pmid": pmid.group(1) if pmid else "",
        "srx": srx,
    }


def fetch_ena_srx(bioproject: str, sample_regex: str = "") -> set[str]:
    """SRX/ERX experiment accessions of an ENA/SRA study (BioProject), metadata only.

    With sample_regex, keep only experiments whose ENA sample_title matches it.
    """
    if sample_regex:
        sraw = cached_get(
            "https://www.ebi.ac.uk/ena/portal/api/search",
            CACHE_DIR / "ena" / f"{bioproject}_sample_titles.tsv",
            params={
                "result": "read_experiment",
                "query": f"study_accession={bioproject}",
                "fields": "experiment_accession,sample_title",
                "format": "tsv",
                "limit": "0",
            },
            sleep_s=0.3,
        )
        if sraw is None:
            return set()
        rows = [
            ln.split("\t") for ln in sraw.decode("utf-8", "replace").splitlines()[1:]
        ]
        return {
            r[0]
            for r in rows
            if len(r) > 2 and re.search(sample_regex, r[2], re.IGNORECASE)
        }
    raw = cached_get(
        "https://www.ebi.ac.uk/ena/portal/api/search",
        CACHE_DIR / "ena" / f"{bioproject}_experiments.tsv",
        params={
            "result": "read_experiment",
            "query": f"study_accession={bioproject}",
            "fields": "experiment_accession,study_title",
            "format": "tsv",
            "limit": "0",
        },
        sleep_s=0.3,
    )
    if raw is None:
        return set()
    lines = raw.decode("utf-8", "replace").splitlines()[1:]
    return {ln.split("\t")[0] for ln in lines if ln.strip()}


def check_url(label: str, url: str) -> str:
    raw = cached_get(url, CACHE_DIR / "urlcheck" / f"{safe_name(label)}.json")
    return "VERIFIED(fetched)" if raw else "UNVERIFIED"


URL_CHECKS: dict[str, str] = {
    "hf:datasets/tahoebio/Tahoe-100M": "https://huggingface.co/api/datasets/tahoebio/Tahoe-100M",
    "hf:datasets/tahoebio/EmeraldBay": "https://huggingface.co/api/datasets/tahoebio/EmeraldBay",
    "hf:datasets/arcinstitute/PIE_arc_vcc_25": "https://huggingface.co/api/datasets/arcinstitute/PIE_arc_vcc_25",
    "figshare:20029387": "https://api.figshare.com/v2/articles/20029387",
}


def build_eval_table() -> tuple[
    pd.DataFrame, dict[str, set[str]], dict[str, dict[str, Any]]
]:
    rows = []
    srx_by_key: dict[str, set[str]] = {}
    doi_titles: dict[str, dict[str, Any]] = {}
    for ds in EVAL_DATASETS:
        dois = [verify_doi(d) for d in ds["dois"]]
        geos = [fetch_geo(g) for g in ds["gse"] if g not in ("GSE92742", "GSE70138")]
        l1000 = [
            {"gse": g, "status": "UNVERIFIED", "title": "", "pmid": "", "srx": set()}
            for g in ds["gse"]
            if g.startswith(("GSE92742", "GSE70138"))
        ]
        geos += l1000
        srx: set[str] = set().union(*(g["srx"] for g in geos)) if geos else set()
        for bp in ds.get("bioproject", []):
            srx |= fetch_ena_srx(bp, ds.get("ena_sample_regex", ""))
        srx_by_key[ds["key"]] = srx
        others = [
            f"{o} [{URL_CHECKS[o] and check_url(o, URL_CHECKS[o])}]"
            if o in URL_CHECKS
            else f"{o} [UNVERIFIED]"
            for o in ds["other"]
        ]
        doi_titles[ds["key"]] = {"dois": dois, "geos": geos}
        rows.append(
            {
                "dataset_key": ds["key"],
                "dataset": ds["name"],
                "assay": ds["assay"],
                "geo_accessions": ";".join(
                    f"{g['gse']} [{g['status']}; PMID {g.get('pmid', '')}; {g['title'][:60]}]"
                    for g in geos
                ),
                "bioprojects": ";".join(ds.get("bioproject", [])),
                "srx_resolved_n": len(srx),
                "dois": ";".join(
                    f"{d['doi']} [{d['status']}; {d['title'][:60]}]" for d in dois
                ),
                "other_ids": ";".join(others),
                "notes": ds["note"],
            }
        )
    return pd.DataFrame(rows), srx_by_key, doi_titles


# --- Census (CELLxGENE Discover) ---
def fetch_census() -> list[dict[str, Any]]:
    """Return full collection records (with dataset titles), cached in chunks of CENSUS_CHUNK."""
    raw = cached_get(CENSUS_COLLECTIONS_URL, CENSUS_DIR / "collections_raw.json")
    if raw is None:
        raise RuntimeError("could not fetch the collections list")
    listing: list[dict[str, Any]] = json.loads(raw)
    ids = [c["collection_id"] for c in listing]
    out: list[dict[str, Any]] = []
    for i in range(0, len(ids), CENSUS_CHUNK):
        chunk_path = CENSUS_DIR / f"collections_detail_{i // CENSUS_CHUNK:03d}.json"
        if chunk_path.exists():
            out.extend(json.loads(chunk_path.read_text()))
            continue

        def one(cid: str) -> dict[str, Any]:
            body = cached_get(
                f"{CENSUS_COLLECTIONS_URL}/{cid}", CENSUS_DIR / "_tmp" / f"{cid}.json"
            )
            return (
                json.loads(body)
                if body
                else {"collection_id": cid, "fetch_failed": True}
            )

        with ThreadPoolExecutor(WORKERS) as pool:
            recs = list(pool.map(one, ids[i : i + CENSUS_CHUNK]))
        if any(r.get("fetch_failed") for r in recs):
            log_event(logger, "phase2.census", "error", chunk=i // CENSUS_CHUNK)
        else:
            atomic_write(chunk_path, json.dumps(recs).encode())
            for cid in ids[i : i + CENSUS_CHUNK]:
                (CENSUS_DIR / "_tmp" / f"{cid}.json").unlink(missing_ok=True)
        out.extend(recs)
        log_event(
            logger, "phase2.census", "ok", chunk=i // CENSUS_CHUNK, collections=len(out)
        )
    return out


def census_text(c: dict[str, Any]) -> tuple[str, str]:
    """Return (identifier text, title text) for a collection record."""
    titles = " | ".join(
        [c.get("name") or ""] + [d.get("title") or "" for d in c.get("datasets", [])]
    )
    ids = " ".join(
        [c.get("doi") or "", c.get("description") or ""]
        + [lk.get("link_url") or "" for lk in c.get("links", [])]
        + [d.get("citation") or "" for d in c.get("datasets", [])]
    )
    return ids.lower(), titles.lower()


# --- HCA (Azul) ---
def fetch_hca() -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    url: str | None = HCA_URL
    params: dict[str, str] | None = {"size": str(HCA_PAGE_SIZE), "catalog": "dcp60"}
    page = 0
    while url:
        path = HCA_DIR / f"projects_page_{page:03d}.json"
        raw = cached_get(url, path, params=params)
        if raw is None:
            log_event(logger, "phase2.hca", "error", page=page)
            break
        doc = json.loads(raw)
        hits.extend(doc["hits"])
        url, params = doc["pagination"].get("next"), None
        page += 1
    return hits


def hca_text(hit: dict[str, Any]) -> tuple[str, str]:
    projs = hit.get("projects", [{}])
    p = projs[0]
    pubs = p.get("publications") or []
    ids = " ".join(
        [str(a.get("accession", "")) for a in (p.get("accessions") or [])]
        + [str(x.get("doi", "")) for x in pubs]
        + [p.get("projectDescription") or ""]
    )
    titles = " | ".join(
        [p.get("projectTitle") or "", p.get("projectShortname") or ""]
        + [x.get("publicationTitle") or "" for x in pubs]
    )
    return ids.lower(), titles.lower()


# --- scBaseCount ---
def fetch_sbc() -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for label, release, quant in SBC_RELEASES:
        url = f"{GCS_BASE}/{release}/metadata/{quant}/Homo_sapiens/sample_metadata.parquet"
        path = ARC_DIR / f"sbc_{release}_{quant}_human_sample_metadata.parquet"
        if cached_get(url, path) is None:
            log_event(logger, "phase2.sbc", "error", release=release)
            continue
        out[label] = pd.read_parquet(path)
        log_event(logger, "phase2.sbc", "ok", release=release, samples=len(out[label]))
    return out


# --- Matching ---
def match_text(ds: dict[str, Any], ids: str, titles: str) -> tuple[str, str]:
    """Return (match_type, reason) for one record's identifier text and title text."""
    for doi in ds["dois"]:
        if doi in ids:
            return "exact", f"DOI {doi}"
    for gse in [*ds["gse"], *ds.get("acc_text", [])]:
        if re.search(rf"\b{gse.lower()}\b", ids):
            return "exact", f"accession {gse}"
    if re.search(ds["strong"], titles) or re.search(ds["strong"], ids):
        return "probable", f"title/description phrase /{ds['strong']}/"
    if ds["weak"] and all(re.search(w, titles + " " + ids) for w in ds["weak"]):
        return "possible", "keywords " + "+".join(ds["weak"])
    return "none", ""


def best_over(
    records: list[tuple[str, str, str, str]], ds: dict[str, Any]
) -> tuple[str, list[str], int]:
    """records: (ids, titles, url, label). Return best match type, evidence strings, hit count."""
    best = "none"
    ev: list[str] = []
    count = 0
    for ids, titles, url, label in records:
        mt, why = match_text(ds, ids, titles)
        if mt == "none":
            continue
        count += 1
        if MATCH_RANK[mt] > MATCH_RANK[best]:
            best, ev = mt, []
        if mt == best and len(ev) < 5:
            ev.append(f"{url} ({label[:60]}; {why})")
    return best, ev, count


def match_sbc(
    ds: dict[str, Any], srx: set[str], sbc: pd.DataFrame, census_ids: set[str]
) -> tuple[str, list[str], str]:
    present = srx & set(sbc["srx_accession"])
    if srx and present:
        return (
            "exact",
            [
                f"{len(present)}/{len(srx)} SRX of the study present in sample_metadata.parquet"
            ],
            f"{len(present)} of {len(srx)} SRX",
        )
    czi = set(sbc["czi_collection_id"].dropna())
    shared = czi & census_ids
    if shared:
        n = int(sbc["czi_collection_id"].isin(shared).sum())
        return (
            "exact",
            [f"CZI collection id {sorted(shared)[0]} referenced by {n} sample rows"],
            f"{n} NRX/SRX rows tagged with the matched CELLxGENE collection",
        )
    names = sbc["czi_collection_name"].fillna("").str.lower()
    hit = names[names.map(lambda t: bool(re.search(ds["strong"], t)))]
    if len(hit):
        return (
            "probable",
            [f"czi_collection_name matches /{ds['strong']}/ in {len(hit)} samples"],
            "",
        )
    note = f"0 of {len(srx)} linked SRX present" if srx else "no SRX accession to test"
    return "none", [], note


def test_strength(ds: dict[str, Any], corpus: str, srx: set[str]) -> str:
    """'identifier' if an accession/DOI could be tested in this corpus, else 'title-only'."""
    if corpus.startswith("scBaseCount"):
        return "identifier" if srx else "title-only"
    return "identifier" if ds["dois"] or ds["gse"] else "title-only"


def main() -> None:
    start = time.perf_counter()
    log_event(logger, "phase2.overlap", "ok", step="start")
    for d in (
        CENSUS_DIR / "_tmp",
        HCA_DIR,
        ARC_DIR,
        CACHE_DIR,
        RESULTS_DIR,
        FIG_PATH.parent,
    ):
        d.mkdir(parents=True, exist_ok=True)

    eval_df, srx_by_key, _ = build_eval_table()
    eval_df.to_csv(RESULTS_DIR / "phase2_eval_datasets.csv.tmp", index=False)
    (RESULTS_DIR / "phase2_eval_datasets.csv.tmp").replace(
        RESULTS_DIR / "phase2_eval_datasets.csv"
    )
    log_event(logger, "phase2.eval", "ok", datasets=len(eval_df))

    census = fetch_census()
    census_recs = [
        (*census_text(c), c.get("collection_url", ""), c.get("name", ""))
        for c in census
        if not c.get("fetch_failed")
    ]
    hca = fetch_hca()
    hca_recs = [
        (
            *hca_text(h),
            f"https://explore.data.humancellatlas.org/projects/{h['projects'][0].get('projectId', '')}",
            h["projects"][0].get("projectTitle", ""),
        )
        for h in hca
    ]
    sbc = fetch_sbc()

    rows = []
    for ds in EVAL_DATASETS:
        res: dict[str, tuple[str, list[str], str]] = {}
        mt, ev, n = best_over(census_recs, ds)
        res[CORPORA[0]] = (
            mt,
            ev,
            f"{n} matching collections of {len(census_recs)} inspected",
        )
        mt, ev, n = best_over(hca_recs, ds)
        res[CORPORA[1]] = (
            mt,
            ev,
            f"{n} matching projects of {len(hca_recs)} inspected",
        )
        for label, frame in sbc.items():
            res[label] = match_sbc(
                ds,
                srx_by_key[ds["key"]],
                frame,
                set(UUID_RE.findall(" ".join(res[CORPORA[0]][1]))),
            )
        for corpus in CORPORA:
            mt, ev, note = res.get(corpus, ("not_inspected", [], "table not fetched"))
            rows.append(
                {
                    "dataset_key": ds["key"],
                    "dataset": ds["name"],
                    "corpus": corpus,
                    "match_type": mt,
                    "evidence_url": " ; ".join(ev),
                    "test_strength": test_strength(ds, corpus, srx_by_key[ds["key"]]),
                    "notes": note,
                }
            )
    out = pd.DataFrame(rows)
    out.to_csv(RESULTS_DIR / "phase2_overlap.csv.tmp", index=False)
    (RESULTS_DIR / "phase2_overlap.csv.tmp").replace(RESULTS_DIR / "phase2_overlap.csv")

    stats = {
        "census_collections_inspected": len(census_recs),
        "census_datasets_inspected": sum(len(c.get("datasets", [])) for c in census),
        "hca_projects_inspected": len(hca_recs),
        "sbc_human_samples": {k: len(v) for k, v in sbc.items()},
    }
    atomic_write(
        RESULTS_DIR / "phase2_cache_stats.json", json.dumps(stats, indent=1).encode()
    )
    draw_matrix(out)
    log_event(
        logger,
        "phase2.overlap",
        "ok",
        dur_ms=int((time.perf_counter() - start) * 1000),
        census_collections=stats["census_collections_inspected"],
        hca_projects=stats["hca_projects_inspected"],
    )


def draw_matrix(df: pd.DataFrame) -> None:
    order = ["none", "possible", "probable", "exact", "not_inspected"]
    colors = ["#e8e8e8", "#fdd49e", "#fc8d59", "#b30000", "#ffffff"]
    keys = [d["key"] for d in EVAL_DATASETS]
    names = {d["key"]: d["name"] for d in EVAL_DATASETS}
    grid = [
        [
            order.index(df[(df.dataset_key == k) & (df.corpus == c)].match_type.iloc[0])
            for c in CORPORA
        ]
        for k in keys
    ]
    fig, ax = plt.subplots(figsize=(10, 0.55 * len(keys) + 2.5))
    ax.imshow(
        grid, cmap=ListedColormap(colors), vmin=0, vmax=len(order) - 1, aspect="auto"
    )
    ax.set_xticks(
        range(len(CORPORA)), [c.replace(" ", "\n", 1) for c in CORPORA], fontsize=10
    )
    ax.set_yticks(range(len(keys)), [names[k] for k in keys], fontsize=9)
    ax.xaxis.tick_top()
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            ax.text(
                j,
                i,
                order[v].replace("_", " ")
                + (
                    "*"
                    if v == 0
                    and df[
                        (df.dataset_key == keys[i]) & (df.corpus == CORPORA[j])
                    ].test_strength.iloc[0]
                    == "title-only"
                    else ""
                ),
                ha="center",
                va="center",
                fontsize=9,
                color="white" if v == 3 else "black",
            )
    ax.set_xticks([x - 0.5 for x in range(len(CORPORA) + 1)], minor=True)
    ax.set_yticks([y - 0.5 for y in range(len(keys) + 1)], minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="both", length=0)
    ax.legend(
        handles=[
            Patch(color=c, label=o.replace("_", " "))
            for o, c in zip(order, colors, strict=True)
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, -0.02),
        ncol=5,
        frameon=False,
    )
    ax.set_title(
        "Metadata-level overlap: CellGemma evaluation sets vs pretraining corpora\n(public manifests only; matrices not inspected)\n* = no DOI/accession testable here; title/keyword check only",
        pad=44,
        fontsize=11,
    )
    fig.tight_layout()
    tmp = FIG_PATH.with_suffix(".tmp.png")
    fig.savefig(tmp, dpi=150)
    tmp.replace(FIG_PATH)
    plt.close(fig)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("phase2.overlap failed")
        sys.exit(1)
