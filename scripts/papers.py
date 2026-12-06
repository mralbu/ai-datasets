"""Images for the paper pages, kept in the repository (both are small and change rarely).

    uv run scripts/papers.py pages [ids…]    first page of each paper -> public/papers/<id>.webp
    uv run scripts/papers.py figures         data for the figures drawn from site datasets
                                             -> src/paper-figures/<name>.json
    uv run scripts/papers.py researchers     verified alphaXiv handles from paper JSON-LD
                                             -> src/researchers.json

pages: downloads the PDF (arXiv for papers with an `arxiv` id, else the `pdf` field of
papers/<id>.yaml), renders page 1 with poppler's pdftoppm and saves a small WebP. Papers that
already have an image are skipped unless --force. A paper with no reachable PDF just has no image.

figures: fetches whole datasets from the Hugging Face dataset viewer and computes what a figure
shows (Fisher's discriminant on all 150 iris flowers, Yule's AR(2) fit on yearly sunspot means,
Box and Jenkins' airline model, PatchTST's patches of an ETT series, Chronos' tokens of an
electricity series).
The figures themselves are Astro components in src/components/figures/.

researchers: fetches each arXiv paper's alphaXiv page (from papers/*.yaml and datasets/*.yaml)
and reads the Schema.org JSON-LD author list to build a verified name -> handle map.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import numpy as np
import polars as pl
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PAPERS = ROOT / "papers"
DATASETS = ROOT / "datasets"
PAGES_OUT = ROOT / "public" / "papers"
FIGURES_OUT = ROOT / "src" / "paper-figures"
RESEARCHERS_OUT = ROOT / "src" / "researchers.json"
PAGE_WIDTH = 520  # px; shown at up to 260 px wide, so sharp on 2x screens
VIEWER = "https://datasets-server.huggingface.co"


def pdf_url(meta: dict) -> str | None:
    if meta.get("arxiv"):
        return f"https://arxiv.org/pdf/{meta['arxiv']}"
    return meta.get("pdf")


def first_page(client: httpx.Client, pid: str, url: str) -> Path:
    r = client.get(url)
    r.raise_for_status()
    if not r.content.startswith(b"%PDF"):
        raise RuntimeError(f"not a PDF ({r.headers.get('content-type')})")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "paper.pdf"
        src.write_bytes(r.content)
        subprocess.run(
            ["pdftoppm", "-f", "1", "-l", "1", "-png", "-scale-to-x", str(PAGE_WIDTH), "-scale-to-y", "-1",
             str(src), str(Path(tmp) / "page")],
            check=True,
        )
        png = next(Path(tmp).glob("page*.png"))
        img = Image.open(png).convert("RGB")
    out = PAGES_OUT / f"{pid}.webp"
    img.save(out, "WEBP", quality=72, method=6)
    return out


def cmd_pages(ids: list[str], force: bool) -> int:
    PAGES_OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(PAPERS.glob("*.yaml"))
    if ids:
        unknown = sorted(set(ids) - {f.stem for f in files})
        if unknown:
            print(f"error: unknown paper ids: {', '.join(unknown)}", file=sys.stderr)
            return 1
        files = [f for f in files if f.stem in ids]
    todo = [f for f in files if force or not (PAGES_OUT / f"{f.stem}.webp").exists()]
    if todo and shutil.which("pdftoppm") is None:
        print("error: pdftoppm not found on PATH (install poppler-utils / poppler)", file=sys.stderr)
        return 1
    failed = 0
    with httpx.Client(follow_redirects=True, timeout=60, headers={"User-Agent": "ai-datasets-site/0.1"}) as client:
        for f in files:
            pid = f.stem
            out = PAGES_OUT / f"{pid}.webp"
            if out.exists() and not force:
                print(f"- {pid}: exists")
                continue
            url = pdf_url(yaml.safe_load(f.read_text()))
            if not url:
                print(f"- {pid}: no PDF source, skipped")
                continue
            try:
                first_page(client, pid, url)
                print(f"- {pid}: {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")
            except Exception as e:  # keep going: one unreachable PDF should not stop the rest
                failed += 1
                print(f"- {pid}: FAILED {url}: {e}", file=sys.stderr)
    return 1 if failed else 0


# ---- figures -------------------------------------------------------------------------------

def viewer_rows(client: httpx.Client, dataset: str, config: str, split: str) -> pl.DataFrame:
    """All rows of a small split, page by page."""
    rows, offset = [], 0
    while True:
        r = client.get(f"{VIEWER}/rows", params={"dataset": dataset, "config": config, "split": split, "offset": offset, "length": 100})
        r.raise_for_status()
        page = r.json()
        rows += [x["row"] for x in page["rows"]]
        offset += len(page["rows"])
        if not page["rows"] or offset >= page["num_rows_total"]:
            return pl.DataFrame(rows)


def viewer_range(client: httpx.Client, dataset: str, config: str, split: str, n: int) -> pl.DataFrame:
    """The first n rows of a split, fetched 100 at a time two requests at a time (the viewer rate-limits)."""
    def page(offset: int) -> list[dict]:
        for attempt in range(8):
            retry_after = None
            try:
                r = client.get(f"{VIEWER}/rows", params={"dataset": dataset, "config": config, "split": split, "offset": offset, "length": 100})
                if r.status_code != 429 and r.status_code < 500:
                    r.raise_for_status()
                    return [x["row"] for x in r.json()["rows"]]
                retry_after = r.headers.get("retry-after")
            except httpx.TransportError:
                pass  # dropped connection: retry like a 429
            wait = 5 * 2 ** min(attempt, 4) + random.random()
            if retry_after and retry_after.isdigit():
                wait = max(wait, float(retry_after))
            time.sleep(wait)
        raise RuntimeError(f"rows at offset {offset} failed after retries")
    cache = ROOT / ".cache" / f"{dataset.replace('/', '__')}-{config}-{split}-{n}.json"
    if cache.exists():
        return pl.DataFrame(json.loads(cache.read_text()))
    with ThreadPoolExecutor(2) as pool:
        pages = list(pool.map(page, range(0, n, 100)))
    rows = [row for p in pages for row in p][:n]
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(rows))
    return pl.DataFrame(rows)


def fisher(client: httpx.Client) -> dict:
    """Fisher's linear discriminant on all 150 flowers: the two discriminant axes of the
    three species (classic multi-class LDA), as Fisher's single function separates them."""
    df = viewer_rows(client, "scikit-learn/iris", "default", "train")
    feats = ["SepalLengthCm", "SepalWidthCm", "PetalLengthCm", "PetalWidthCm"]
    X = df.select(feats).to_numpy().astype(float)
    y = df["Species"].to_list()
    classes = sorted(set(y))
    mu = X.mean(0)
    Sw = np.zeros((4, 4))
    Sb = np.zeros((4, 4))
    for c in classes:
        Xc = X[[i for i, v in enumerate(y) if v == c]]
        mc = Xc.mean(0)
        Sw += (Xc - mc).T @ (Xc - mc)
        Sb += len(Xc) * np.outer(mc - mu, mc - mu)
    vals, vecs = np.linalg.eig(np.linalg.solve(Sw, Sb))
    order = np.argsort(-vals.real)
    W = vecs[:, order[:2]].real
    W /= np.linalg.norm(W, axis=0)
    Z = (X - mu) @ W
    # Orient the first axis so setosa is on the left.
    setosa = [i for i, v in enumerate(y) if v == classes[0]]
    if Z[setosa, 0].mean() > 0:
        Z[:, 0] *= -1
        W[:, 0] *= -1
    share = vals.real[order[:2]] / vals.real[order].sum()
    return {
        "features": feats,
        "weights": [[round(float(v), 4) for v in W[:, k]] for k in range(2)],
        "share": [round(float(s), 4) for s in share],
        "points": [
            {"ld1": round(float(Z[i, 0]), 3), "ld2": round(float(Z[i, 1]), 3), "species": y[i].removeprefix("Iris-"),
             "petal_length": float(X[i, 2]), "petal_width": float(X[i, 3])}
            for i in range(len(y))
        ],
    }


def yule(client: httpx.Client) -> dict:
    """Yearly mean sunspot numbers from 1818 (the start of the daily record) to 1924, the end of
    Yule's data, with his AR(2) model:
    x_t = a + b1 x_{t-1} + b2 x_{t-2} + e_t, fitted by least squares, and its one-step predictions."""
    # Daily rows from 1818-01-01; only the years up to 1924 are needed, so page through the
    # dataset viewer (its Parquet files are served from a CDN this project does not need).
    days = (date(1925, 1, 1) - date(1818, 1, 1)).days
    df = viewer_range(client, "juliensimon/silso-sunspot-number", "default", "train", days)
    yearly = (
        df.select(pl.col("date").str.to_datetime().dt.year().alias("year"), pl.col("sunspot_number").cast(pl.Float64).alias("v"))
        .filter(pl.col("v") >= 0)
        .group_by("year").agg(pl.col("v").mean(), pl.len().alias("days"))
        .filter((pl.col("year") <= 1924) & (pl.col("days") >= 180))
        .sort("year")
    )
    # Years with too few observed days (1835–1837) are left out; the model is fitted only on
    # years whose two previous years are both present, so it never spans a gap.
    by_year = dict(zip(yearly["year"].to_list(), yearly["v"].to_list()))
    years = sorted(by_year)
    fit_years = [t for t in years if t - 1 in by_year and t - 2 in by_year]
    A = np.array([[1.0, by_year[t - 1], by_year[t - 2]] for t in fit_years])
    target = np.array([by_year[t] for t in fit_years])
    coef, *_ = np.linalg.lstsq(A, target, rcond=None)
    pred = dict(zip(fit_years, A @ coef))
    resid = target - A @ coef
    # The damped "pendulum": the period implied by the AR(2) roots.
    roots = np.roots([1, -coef[1], -coef[2]])
    period = float(2 * np.pi / abs(np.angle(roots[0]))) if np.iscomplex(roots[0]) else None
    return {
        "source": "juliensimon/silso-sunspot-number: daily values averaged per year, 1818–1924",
        "coef": {"a": round(float(coef[0]), 2), "b1": round(float(coef[1]), 3), "b2": round(float(coef[2]), 3)},
        "period": round(period, 1) if period else None,
        "r2": round(float(1 - resid.var() / target.var()), 3),
        "missing": sorted(set(range(years[0], years[-1] + 1)) - set(years)),
        "points": [{"year": t, "actual": round(float(by_year[t]), 1), "fit": round(float(pred[t]), 1) if t in pred else None} for t in years],
    }


def airline(client: httpx.Client) -> dict:
    """Box and Jenkins' airline model on Series G (Air Passengers): ARIMA(0,1,1)x(0,1,1)_12 on
    log passengers, (1-B)(1-B^12) z_t = (1 - theta B)(1 - Theta B^12) a_t, fitted by conditional
    least squares on 1949–1957 and forecast 36 months ahead with 95% intervals."""
    df = viewer_rows(client, "duol/airpassengers", "default", "train")
    months, y = df["Month"].to_list(), df["#Passengers"].cast(pl.Float64).to_numpy()
    z, n_fit, horizon = np.log(y), 108, 36

    def residuals(th: float, Th: float, zz: np.ndarray) -> np.ndarray:
        w = zz[13:] - zz[12:-1] - zz[1:-12] + zz[:-13]
        e = np.zeros(len(w) + 13)
        for t in range(len(w)):  # e[t+13] is the shock at w[t]; earlier shocks start at zero
            e[t + 13] = w[t] + th * e[t + 12] + Th * e[t + 1] - th * Th * e[t]
        return e

    def sse(th: float, Th: float) -> float:
        return float((residuals(th, Th, z[:n_fit])[13:] ** 2).sum())

    # Coarse grid, then a finer one around the best point.
    grid = np.linspace(-0.95, 0.95, 39)
    th, Th = min(((a, b) for a in grid for b in grid), key=lambda ab: sse(*ab))
    for step in (0.01, 0.001):
        fine = [(th + i * step, Th + j * step) for i in range(-5, 6) for j in range(-5, 6)]
        th, Th = min(fine, key=lambda ab: sse(*ab))
    e = residuals(th, Th, z[:n_fit])
    sigma2 = float((e[13:] ** 2).mean())
    # Forecast: future shocks are zero; the model is integrated back through both differences.
    zz, ee = list(z[:n_fit]), list(e)
    for _ in range(horizon):
        t = len(zz)
        w_hat = -th * ee[-1] - Th * ee[-12] + th * Th * ee[-13]
        zz.append(zz[t - 1] + zz[t - 12] - zz[t - 13] + w_hat)
        ee.append(0.0)
    # psi weights of (1 - th B)(1 - Th B^12) / ((1 - B)(1 - B^12)) for the interval widths.
    tc = {0: 1.0, 1: -th, 12: -Th, 13: th * Th}
    psi = []
    for j in range(horizon):
        v = tc.get(j, 0.0) + sum(c * psi[j - k] for k, c in ((1, 1.0), (12, 1.0), (13, -1.0)) if j - k >= 0)
        psi.append(v)
    sd = np.sqrt(sigma2 * np.cumsum(np.square(psi)))
    fc = np.array(zz[n_fit:])
    actual = y[n_fit:]
    mape = float(np.mean(np.abs(np.exp(fc) - actual) / actual))
    inside = int(np.sum((actual >= np.exp(fc - 1.96 * sd)) & (actual <= np.exp(fc + 1.96 * sd))))
    return {
        "source": "duol/airpassengers: monthly international airline passengers, thousands, 1949–1960",
        "theta": round(th, 3), "Theta": round(Th, 3), "fit_until": months[n_fit - 1],
        "mape": round(mape, 4), "inside95": inside, "horizon": horizon,
        "points": [
            {"month": m, "actual": float(v),
             **({"fc": round(float(np.exp(fc[i - n_fit])), 1),
                 "lo": round(float(np.exp(fc[i - n_fit] - 1.96 * sd[i - n_fit])), 1),
                 "hi": round(float(np.exp(fc[i - n_fit] + 1.96 * sd[i - n_fit])), 1)} if i >= n_fit else {})}
            for i, (m, v) in enumerate(zip(months, y))
        ],
    }


def patchtst(client: httpx.Client) -> dict:
    """PatchTST's default input on ETTh1: a 336-hour look-back of oil temperature (OT), padded
    with S copies of its last value and cut into patches of length P = 16 with stride S = 8,
    N = floor((L - P) / S) + 2 = 42 patches."""
    L, P, S = 336, 16, 8
    df = viewer_range(client, "ailuntz/ETT-small", "default", "train", L)  # rows 0–17,419 are ETTh1
    ot = df["OT"].cast(pl.Float64).to_list()
    n = (L - P) // S + 2
    return {
        "source": "ailuntz/ETT-small: ETTh1, the first 336 hours from 2016-07-01, oil temperature (°C)",
        "L": L, "P": P, "S": S, "N": n, "start": df["date"][0],
        "patches": [[k * S, k * S + P] for k in range(n)],  # [start, end) in the padded series
        "points": [{"t": i, "ot": round(v, 2)} for i, v in enumerate(ot)],
    }


def chronos(client: httpx.Client) -> dict:
    """Chronos' tokenizer on a 512-step context of one electricity client (15-minute kW, from the
    corpus Chronos was trained on): mean scaling s = mean |x|, then uniform binning of x / s into
    B = 4094 bins with centers from -15 to 15 (paper, sections 3.1 and 5.2). Token j is bin j of
    equation (1); the released code adds an offset for the PAD and EOS tokens."""
    C, B, lo, hi = 512, 4094, -15.0, 15.0

    def client_row(i: int) -> dict:
        cache = ROOT / ".cache" / f"electricity_15min-{i}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        r = client.get(f"{VIEWER}/rows", params={"dataset": "autogluon/chronos_datasets", "config": "electricity_15min", "split": "train", "offset": i, "length": 1})
        r.raise_for_status()
        row = r.json()["rows"][0]["row"]
        row = {"id": row["id"], "timestamp": row["timestamp"][-C:], "kw": row["consumption_kW"][-C:]}
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(json.dumps(row))
        return row

    # The first clients with the finest readings (most distinct values) in their last 512 steps.
    rows = [client_row(i) for i in range(6)]
    row = max(rows, key=lambda r: len(set(r["kw"])))
    x = np.array(row["kw"], dtype=float)
    s = float(np.abs(x).mean())
    centers = np.linspace(lo, hi, B)
    edges = (centers[:-1] + centers[1:]) / 2
    tokens = np.searchsorted(edges, x / s, side="right") + 1  # 1..B, as in equation (1)
    return {
        "source": f"autogluon/chronos_datasets, electricity_15min, client {row['id']}: the last 512 readings",
        "client": row["id"], "C": C, "B": B, "scale": round(s, 3), "bin_kw": round(30 * s / (B - 1), 4),
        "start": row["timestamp"][0], "end": row["timestamp"][-1],
        "points": [{"kw": round(float(v), 2), "scaled": round(float(v / s), 4), "token": int(k)} for v, k in zip(x, tokens)],
    }


FIGURES = {"fisher-1936": fisher, "yule-1927": yule, "box-jenkins": airline, "patchtst": patchtst, "chronos": chronos}


def cmd_figures(names: list[str]) -> int:
    unknown = sorted(set(names) - set(FIGURES))
    if unknown:
        print(f"error: unknown figures: {', '.join(unknown)} (known: {', '.join(FIGURES)})", file=sys.stderr)
        return 1
    FIGURES_OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        for name, fn in FIGURES.items():
            if names and name not in names:
                continue
            data = fn(client)
            (FIGURES_OUT / f"{name}.json").write_text(json.dumps(data, separators=(",", ":")) + "\n")
            print(f"- {name}: {len(data['points'])} points")
    return 0


# ---- researchers ---------------------------------------------------------------------------

ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})")
LD_JSON_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
HANDLE_RE = re.compile(r"^https?://(?:www\.)?alphaxiv\.org/@([A-Za-z0-9._-]+)$")


# Manually verified alphaXiv handles for researchers who cannot be discovered from arXiv paper
# JSON-LD alone: authors of non-arXiv papers/datasets, name variants (middle initials, order,
# nicknames), and arXiv papers where alphaXiv's paper JSON-LD omits the profile URL.
EXTRA_RESEARCHERS: dict[str, str] = {
    # Name variants of researchers already on arXiv papers in this repo
    "C. V. Jawahar": "c-v-jawahar",
    "Ed H. Chi": "ed-h-chi",
    "Geoffrey E. Hinton": "geoffrey-hinton",
    "Huy V. Vo": "huy-v-vo",
    "Jeff Wu": "jeffrey-wu",
    "Jimmy Ba": "jimmy-ba",
    "Li Fei-Fei": "li-fei-fei",
    "Md. Mostofa Ali Patwary": "mostofa-patwary",
    "Samuel Bowman": "samuel-r-bowman",
    "Wen-tau Yih": "scott-wen-tau-yih",
    "Yura Burda": "yuri-burda",
    # arXiv papers whose alphaXiv JSON-LD omits the author's profile URL
    "Enamul Hoque": "enamul-hoque-prince",
    "M. Emre Celebi": "m-emre-celebi-spie-fellow",
    "Minesh Mathew": "minesh-mathew-mineess-maatyu",
    "Soren Dunn": "soren-dunn",
    "Szymon Sidor": "szymon-sidor",
    "Tim Januschowski": "tim-januschowski",
    "Wan-Yen Lo": "wan-yen-lo",
    # Authors/creators of non-arXiv papers and datasets with verified alphaXiv profiles
    "Alex Krizhevsky": "alex-krizhevsky",
    "Alice Lai": "alice-lai",
    "Andreas Geiger": "andreas-geiger",
    "Andrew L. Maas": "andrew-l-maas",
    "Andrew Y. Ng": "andrew-ng",
    "Ankur Parikh": "ankur-p-parikh",
    "Antonio Torralba": "antonio-torralba",
    "Arjun Krishnakumar": "arjun-krishnakumar",
    "Badrul Sarwar": "badrul-m-sarwar",
    "Bolei Zhou": "bolei-zhou",
    "Chris Alberti": "chris-alberti",
    "Chris Williams": "chris-williams",
    "Corinna Cortes": "corinna-cortes",
    "Daniel P. W. Ellis": "daniel-p-w-ellis",
    "Daniel Povey": "daniel-povey",
    "David Luan": "david-luan",
    "Derek Hoiem": "derek-hoiem",
    "Elad Hazan": "elad-hazan",
    "Evangelos Spiliotis": "evangelos-spiliotis",
    "George Dahl": "george-e-dahl",
    "George Karypis": "george-karypis",
    "Guoguo Chen": "guoguo-chen",
    "Hang Zhao": "hang-zhao",
    "Ishaan Gulrajani": "ishaan-gulrajani",
    "James Martens": "james-martens",
    "Jennimaria Palomaki": "jennimaria-palomaki",
    "Jia Deng": "jia-deng",
    "John Duchi": "john-duchi",
    "John Riedl": "john-riedl",
    "John Winn": "john-winn",
    "Jort F. Gemmeke": "jort-f-gemmeke",
    "Joseph Konstan": "joseph-a-konstan",
    "Julia Hockenmaier": "julia-hockenmaier",
    "Kai Li": "kai-li",
    "Luc Van Gool": "luc-van-gool",
    "Michael Collins": "michael-collins",
    "Nathan Silberman": "nathan-silberman",
    "Nitish Srivastava": "nitish-srivastava",
    "Ondřej Bojar": "ondrej-bojar",
    "Philip Lenz": "philip-lenz",
    "Pushmeet Kohli": "pushmeet-kohli",
    "Raquel Urtasun": "raquel-urtasun",
    "Rob Fergus": "rob-fergus",
    "Robin Tibor Schirrmeister": "robin-tibor-schirrmeister",
    "Rohan Taori": "rohan-taori",
    "Sanja Fidler": "sanja-fidler",
    "Sanjeev Khudanpur": "sanjeev-khudanpur",
    "Shawn Newsam": "shawn-newsam",
    "Shi Bin Hoo": "shi-bin-liam-hoo",
    "Slav Petrov": "slav-petrov",
    "Spyros Makridakis": "spyros-makridakis",
    "Tatsunori B. Hashimoto": "tatsunori-hashimoto",
    "Tianyi Zhang": "tianyi-zhang-2",
    "Tim Salimans": "tim-salimans",
    "Tom Kwiatkowski": "tom-kwiatkowski",
    "Vinod Nair": "vinod-nair",
    "Wei Dong": "wei-dong",
    "Xavier Glorot": "xavier-glorot",
    "Xavier Puig": "xavier-puig",
    "Xuechen Li": "xuechen-li",
    "Yann Dubois": "yann-dubois",
    "Yann LeCun": "yann-lecun",
}


def _norm_name(s: str) -> str:
    s = s.replace("Ł", "L").replace("ł", "l").replace("İ", "I").replace("ı", "i")
    s = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").lower()


def _site_arxiv_people() -> dict[str, str]:
    """Map each referenced arXiv id to the normalized authors/creators text of entries citing it."""
    by_id: dict[str, list[str]] = {}
    for f in sorted(PAPERS.glob("*.yaml")):
        meta = yaml.safe_load(f.read_text())
        if meta.get("arxiv"):
            by_id.setdefault(str(meta["arxiv"]), []).append(meta.get("authors", ""))
    for f in sorted(DATASETS.glob("*.yaml")):
        meta = yaml.safe_load(f.read_text())
        u = (meta.get("paper") or {}).get("url", "")
        if m := ARXIV_RE.search(u):
            by_id.setdefault(m.group(1), []).append(meta.get("creators", ""))
    return {aid: _norm_name("\n".join(chunks)) for aid, chunks in sorted(by_id.items())}


def _site_people_text() -> str:
    chunks: list[str] = []
    for f in sorted(PAPERS.glob("*.yaml")):
        chunks.append(yaml.safe_load(f.read_text()).get("authors", ""))
    for f in sorted(DATASETS.glob("*.yaml")):
        chunks.append(yaml.safe_load(f.read_text()).get("creators", ""))
    return "\n".join(chunks)


def _fetch_alphaxiv_authors(client: httpx.Client, arxiv_id: str) -> tuple[str, list[tuple[str, str]]]:
    r = client.get(f"https://www.alphaxiv.org/abs/{arxiv_id}")
    r.raise_for_status()
    out: list[tuple[str, str]] = []
    for blk in LD_JSON_RE.findall(r.text):
        try:
            data = json.loads(blk)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if not isinstance(it, dict) or not isinstance(it.get("author"), list):
                continue
            for a in it["author"]:
                if not isinstance(a, dict):
                    continue
                name = (a.get("name") or "").strip()
                url = (a.get("url") or "").strip()
                if name and (m := HANDLE_RE.match(url)):
                    out.append((name, m.group(1)))
    return arxiv_id, out


def _name_in_text(norm_name: str, text: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(norm_name)}(?![a-z0-9])", text))


def cmd_researchers() -> int:
    arxiv_people = _site_arxiv_people()
    arxiv_ids = list(arxiv_people)
    haystack = _norm_name(_site_people_text())
    local_by_norm: dict[str, set[str]] = {}
    all_by_norm: dict[str, set[str]] = {}
    display_name: dict[str, str] = {}
    failed = 0

    with httpx.Client(follow_redirects=True, timeout=30, headers={"User-Agent": "ai-datasets-site/0.1"}) as client:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_fetch_alphaxiv_authors, client, aid) for aid in arxiv_ids]
            for fut, aid in zip(futs, arxiv_ids):
                try:
                    _, pairs = fut.result()
                except Exception as e:
                    failed += 1
                    print(f"- {aid}: FAILED ({e})", file=sys.stderr)
                    continue
                paper_text = arxiv_people[aid]
                for name, handle in pairs:
                    k = _norm_name(name)
                    all_by_norm.setdefault(k, set()).add(handle)
                    if _name_in_text(k, paper_text):
                        local_by_norm.setdefault(k, set()).add(handle)
                    display_name.setdefault(k, name)

    # Keep unambiguous handles for researchers who appear in at least one paper or dataset entry.
    # Prefer handles from entries that explicitly list the author so an unrelated namesake in a
    # large consortium paper (e.g. DeepSeek-R1) does not shadow a cited author.
    resolved: dict[str, str] = {}
    conflicts: list[tuple[str, list[str]]] = []
    for k, all_handles in sorted(all_by_norm.items()):
        if not _name_in_text(k, haystack):
            continue
        handles = local_by_norm.get(k) or all_handles
        if len(handles) > 1:
            conflicts.append((display_name[k], sorted(handles)))
            continue
        resolved[display_name[k]] = next(iter(handles))

    resolved_norms = {_norm_name(name) for name in resolved}
    for name, handle in EXTRA_RESEARCHERS.items():
        k = _norm_name(name)
        if k not in resolved_norms and _name_in_text(k, haystack):
            resolved[name] = handle
            resolved_norms.add(k)

    resolved = dict(sorted(resolved.items(), key=lambda kv: _norm_name(kv[0])))
    RESEARCHERS_OUT.write_text(json.dumps(resolved, indent=2, ensure_ascii=False) + "\n")
    print(f"checked {len(arxiv_ids)} arXiv papers ({failed} failed) -> {len(resolved)} verified researchers in {RESEARCHERS_OUT.relative_to(ROOT)}")
    if conflicts:
        print(f"skipped {len(conflicts)} ambiguous name(s):", file=sys.stderr)
        for name, handles in conflicts:
            print(f"  - {name}: {', '.join(handles)}", file=sys.stderr)
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pages")
    p.add_argument("ids", nargs="*")
    p.add_argument("--force", action="store_true")
    f = sub.add_parser("figures")
    f.add_argument("names", nargs="*")
    sub.add_parser("researchers")
    a = ap.parse_args()
    if a.cmd == "pages":
        return cmd_pages(a.ids, a.force)
    if a.cmd == "figures":
        return cmd_figures(a.names)
    return cmd_researchers()


if __name__ == "__main__":
    sys.exit(main())
