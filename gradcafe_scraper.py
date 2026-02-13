#!/usr/bin/env python3
"""
GradCafe Admission Results Scraper

Scrapes https://www.thegradcafe.com/survey/ for admission results using GradCafe's
filter fields: School (institution), Program, Degree Type. Supports a config file
to define a list of programs to monitor.

Data captured: School, Program, Decision, Added On, result URL (for verification),
International/American, GPA, GRE (if reported), notes, etc.

Run on a schedule (e.g. daily via cron) to detect new reports. Saves to JSON/CSV
for analysis.
"""

import csv
import json
import ssl
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError

from bs4 import BeautifulSoup

# SSL workaround for macOS
ssl._create_default_https_context = ssl._create_unverified_context

BASE_URL = "https://www.thegradcafe.com"
SURVEY_URL = f"{BASE_URL}/survey"
DEFAULT_PROGRAMS_PATH = Path(__file__).parent / "programs.json"

# GradCafe season values: "Fall 2026" -> F26, "Spring 2026" -> S26
SEASON_MAP = {
    "Fall 2026": "F26", "Spring 2026": "S26",
    "Fall 2025": "F25", "Spring 2025": "S25",
    "Fall 2024": "F24", "Spring 2024": "S24",
    "Fall 2023": "F23", "Spring 2023": "S23",
    "Fall 2022": "F22", "Spring 2022": "S22",
    "Fall 2021": "F21", "Spring 2021": "S21",
    "Spring 2020": "S20", "Spring 2019": "S19",
}


@dataclass
class AdmissionResult:
    result_id: str
    result_url: str
    school: str
    program: str
    degree_type: str
    added_on: str
    decision: str
    decision_type: str
    season: Optional[str] = None
    domestic_status: Optional[str] = None
    gpa: Optional[str] = None
    gre_total: Optional[str] = None
    gre_verbal: Optional[str] = None
    gre_aw: Optional[str] = None
    notes: Optional[str] = None
    scraped_at: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")

    def to_dict(self) -> dict:
        return asdict(self)

    def to_csv_row(self) -> dict:
        return self.to_dict()


def load_config(programs_path: Path) -> Dict[str, Any]:
    if not programs_path.exists():
        return {"update_interval_days": 1, "programs": []}
    data = json.loads(programs_path.read_text(encoding="utf-8"))
    programs = data.get("programs", [])
    if not isinstance(programs, list):
        programs = []
    return {
        "update_interval_days": data.get("update_interval_days", 1),
        "programs": programs,
    }


def _parse_program_cell(text: str) -> Tuple[str, str]:
    for degree in ["PhD", "Masters", "MFA", "MBA", "JD", "EdD", "PsyD"]:
        if degree in text:
            idx = text.find(degree)
            program = text[:idx].strip()
            return program, degree
    return text.strip(), ""


def _parse_detail_badges(cell) -> dict:
    info = {}
    if not cell:
        return info
    for div in cell.find_all("div", class_=lambda x: x and "tw-inline-flex" in str(x)):
        text = div.get_text(strip=True)
        if not text:
            continue
        if "Fall " in text or "Spring " in text:
            info["season"] = text
        elif text in ("American", "International"):
            info["domestic_status"] = text
        elif text.startswith("GPA "):
            info["gpa"] = text.replace("GPA ", "").strip()
        elif text.startswith("GRE AW "):
            info["gre_aw"] = text.replace("GRE AW ", "").strip()
        elif text.startswith("GRE V "):
            info["gre_verbal"] = text.replace("GRE V ", "").strip()
        elif text.startswith("GRE ") and "GRE AW" not in text and "GRE V" not in text:
            info["gre_total"] = text.replace("GRE ", "").strip()
    return info


def _matches_program(result: AdmissionResult, school: str, program: str) -> bool:
    if not school and not program:
        return True
    school_ok = not school or (school.lower() in result.school.lower())
    program_ok = not program or (program.lower() in result.program.lower()) or (program.lower() in f"{result.program} {result.degree_type}".lower())
    return school_ok and program_ok


def _extract_decision_type(decision_text: str) -> str:
    for t in ["Accepted", "Rejected", "Interview", "Wait listed"]:
        if t in decision_text:
            return t
    return decision_text


def fetch_page(url: str, page: Optional[int] = None) -> str:
    if page and page > 1:
        url = f"{url}&page={page}" if "?" in url else f"{url}?page={page}"
    req = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
    )
    with urlopen(req, timeout=20) as f:
        return f.read().decode()


def _season_to_gradcafe(season: Optional[str]) -> Optional[str]:
    if not season:
        return None
    return SEASON_MAP.get(season.strip()) or (season if len(season) <= 4 else None)


def _build_survey_url(
    institution: Optional[str] = None,
    program: Optional[str] = None,
    degree: Optional[str] = None,
    season: Optional[str] = None,
    query: Optional[str] = None,
    sort: str = "newest",
) -> str:
    params = {"sort": sort}
    if institution:
        params["institution"] = institution
    if program:
        params["program"] = program
    if degree:
        params["degree"] = degree
    season_val = _season_to_gradcafe(season)
    if season_val:
        params["season"] = season_val
    if query and not (institution or program or degree):
        params["q"] = query
    return f"{SURVEY_URL}?{urlencode(params)}"


def _parse_results_table(soup, results: List[AdmissionResult]) -> None:
    table = soup.find("table")
    if not table:
        return
    rows = table.find_all("tr")
    i = 1
    while i < len(rows):
        row = rows[i]
        cells = row.find_all(["td", "th"])

        if len(cells) == 5:
            school = cells[0].get_text(strip=True)
            program_cell = cells[1].get_text(strip=True)
            program, degree_type = _parse_program_cell(program_cell)
            added_on = cells[2].get_text(strip=True)
            decision = cells[3].get_text(strip=True)

            result_url = ""
            result_id = ""
            for a in cells[4].find_all("a", href=True):
                href = a.get("href", "")
                if "/result/" in href:
                    result_id = href.split("/result/")[-1].split("/")[0].split("#")[0]
                    result_url = f"{BASE_URL}/result/{result_id}" if not href.startswith("http") else href
                    break

            detail_info = {}
            notes = None
            if i + 1 < len(rows):
                next_cell = rows[i + 1].find("td")
                if next_cell and next_cell.get("colspan"):
                    detail_info = _parse_detail_badges(next_cell)
                    i += 1
                    if i + 1 < len(rows):
                        notes_cell = rows[i + 1].find("td")
                        if notes_cell and notes_cell.get("colspan"):
                            notes_text = notes_cell.get_text(strip=True)
                            if notes_text and not any(
                                x in notes_text
                                for x in ["Accepted on", "Rejected on", "Interview on", "Wait listed on", "Fall ", "Spring "]
                            ):
                                notes = notes_text
                                i += 1

            results.append(
                AdmissionResult(
                    result_id=result_id,
                    result_url=result_url,
                    school=school,
                    program=program,
                    degree_type=degree_type,
                    added_on=added_on,
                    decision=decision,
                    decision_type=_extract_decision_type(decision),
                    season=detail_info.get("season"),
                    domestic_status=detail_info.get("domestic_status"),
                    gpa=detail_info.get("gpa"),
                    gre_total=detail_info.get("gre_total"),
                    gre_verbal=detail_info.get("gre_verbal"),
                    gre_aw=detail_info.get("gre_aw"),
                    notes=notes,
                )
            )
        i += 1


def scrape_survey(
    institution: Optional[str] = None,
    program: Optional[str] = None,
    degree: Optional[str] = None,
    season: Optional[str] = None,
    query: Optional[str] = None,
    sort: str = "newest",
    max_pages: int = 1,
    delay_seconds: float = 1.0,
) -> List[AdmissionResult]:
    url = _build_survey_url(
        institution=institution,
        program=program,
        degree=degree,
        season=season,
        query=query,
        sort=sort,
    )
    results: List[AdmissionResult] = []

    for page in range(1, max_pages + 1):
        try:
            html = fetch_page(url, page if page > 1 else None)
        except URLError as e:
            print(f"Error fetching page {page}: {e}")
            break
        soup = BeautifulSoup(html, "html.parser")
        _parse_results_table(soup, results)
        if page < max_pages:
            time.sleep(delay_seconds)

    return results


def scrape_programs(
    config: Dict[str, Any],
    max_pages_per_program: int = 1,
    delay_between_programs: float = 2.0,
) -> List[AdmissionResult]:
    programs = config.get("programs", [])
    if not programs:
        return []

    all_results: List[AdmissionResult] = []
    seen_ids: Set[str] = set()

    for i, p in enumerate(programs):
        school = p.get("school", "")
        program = p.get("program", "")
        degree = p.get("degree", "PhD")
        season = p.get("season")
        label = f"{school} | {program} | {degree}"
        if season:
            label += f" | {season}"
        print(f"  [{i + 1}/{len(programs)}] {label}...")
        results = scrape_survey(
            institution=school,
            program=program,
            degree=degree,
            season=season,
            max_pages=max_pages_per_program,
            delay_seconds=1.0,
        )
        for r in results:
            if r.result_id and r.result_id not in seen_ids:
                if _matches_program(r, school, program):
                    seen_ids.add(r.result_id)
                    all_results.append(r)
        if i < len(programs) - 1:
            time.sleep(delay_between_programs)

    return all_results


def _parse_added_on(added_on: str) -> datetime:
    try:
        return datetime.strptime(added_on.strip(), "%B %d, %Y")
    except ValueError:
        try:
            return datetime.strptime(added_on.strip(), "%b %d, %Y")
        except ValueError:
            return datetime.min


def sort_results_by_added_on(results: List[AdmissionResult], newest_first: bool = True) -> List[AdmissionResult]:
    return sorted(
        results,
        key=lambda r: _parse_added_on(r.added_on),
        reverse=newest_first,
    )


def load_known_ids(data_dir: Path) -> Set[str]:
    state_file = data_dir / "last_state.json"
    if not state_file.exists():
        return set()
    try:
        data = json.loads(state_file.read_text())
        return set(data.get("known_result_ids", []))
    except (json.JSONDecodeError, TypeError):
        return set()


def save_state(data_dir: Path, results: List[AdmissionResult], known_ids: Set[str]) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    results = sort_results_by_added_on(results)
    now = datetime.utcnow().strftime("%Y-%m-%dT%H%M%SZ")

    all_ids = known_ids | {r.result_id for r in results}
    ids_list = list(all_ids)[-2000:]

    (data_dir / "last_state.json").write_text(
        json.dumps(
            {"last_run": now, "known_result_ids": ids_list, "last_result_count": len(results)},
            indent=2,
        )
    )

    snapshot_file = data_dir / f"results_{datetime.utcnow().strftime('%Y-%m-%d')}.json"
    snapshot_file.write_text(
        json.dumps(
            {"scraped_at": now, "count": len(results), "results": [r.to_dict() for r in results]},
            indent=2,
            ensure_ascii=False,
        )
    )

    if results:
        csv_file = data_dir / f"results_{datetime.utcnow().strftime('%Y-%m-%d')}.csv"
        with open(csv_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=asdict(results[0]).keys())
            writer.writeheader()
            for r in results:
                writer.writerow(r.to_dict())


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Scrape GradCafe admission results. Programs mode: use programs.json. Query mode: --no-config -q KEYWORD."
    )
    parser.add_argument("--programs", "-c", type=Path, default=DEFAULT_PROGRAMS_PATH)
    parser.add_argument("--no-config", action="store_true")
    parser.add_argument("--query", "-q", default="PhD")
    parser.add_argument("--pages", "-p", type=int, default=1)
    parser.add_argument("--output-dir", "-o", default="data")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    run_scrape(args)


def run_scrape(args: Any) -> Tuple[List[AdmissionResult], List[AdmissionResult]]:
    data_dir = Path(args.output_dir)

    config = load_config(args.programs) if not args.no_config else {"programs": []}
    programs = config.get("programs", [])
    use_programs_mode = not args.no_config and bool(programs)

    if use_programs_mode:
        print(f"Programs mode | config: {args.programs}")
        print(f"Programs: {len(programs)} | update_interval_days: {config.get('update_interval_days', 1)}")
        print("Fetching GradCafe results...")
        results = scrape_programs(config, max_pages_per_program=args.pages)
    else:
        query = args.query or "PhD"
        print(f"Query mode | keyword: {query}")
        print("Fetching GradCafe results...")
        results = scrape_survey(query=query, max_pages=args.pages)

    results = sort_results_by_added_on(results)
    print(f"Scraped {len(results)} results.")

    if not results:
        print("No results found.")
        return [], []

    known_ids = load_known_ids(data_dir) if not args.no_save else set()
    new_results = [r for r in results if r.result_id and r.result_id not in known_ids]
    print(f"New reports (not seen before): {len(new_results)}")

    if new_results:
        print("\n--- New results ---")
        for r in new_results[:10]:
            print(f"  {r.school} | {r.program} {r.degree_type} | {r.decision} | {r.domestic_status or '-'}")
            print(f"    {r.result_url}")
        if len(new_results) > 10:
            print(f"  ... and {len(new_results) - 10} more")

    if not args.no_save and results:
        save_state(data_dir, results, known_ids)
        print(f"\nSaved to {data_dir}/")

    return results, new_results


if __name__ == "__main__":
    main()
