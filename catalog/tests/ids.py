"""ID 검사 공통 로직: 매핑(notes/FEATURE_MAP.md)과 테스트 주석이 CLAUDE.md 「ID 규칙」 · 「매핑 형식」에 맞는지 본다.

각 함수는 어긋난 곳을 사람이 읽는 문장의 목록으로 돌려준다(빈 목록이면 통과).
"""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
MAP_PATH = APP / "notes" / "FEATURE_MAP.md"
TEST_APPS = ("catalog", "reservations")

DOMAINS = "CATALOG|PRICING|PICKUP|COMMON"
FEATURE_ID = re.compile(rf"F-({DOMAINS})-(\d{{3}})")
TEST_ID = re.compile(rf"T-({DOMAINS})-(\d{{3}})-(FUNC|REG|INT|PERF)-(\d{{3}})")
ANY_ID = re.compile(r"(?<![\w-])[FT]-[A-Z]+-\d+(?:-[A-Z]+-\d+)?")  # 형식이 틀린 ID도 찾는다
MAP_TEST = re.compile(r"(\S+)\s*→\s*`?(test_\w+)`?\s*\((.+\s→\s.+)\)")
TEST_DEF = re.compile(r"\s*(?:async\s+)?def (test_\w+)\(")
# 「# 기능: 기능 이름 (R4) · F-… · T-…」. 검증 기준에 번호가 없는 기능은 괄호를 뺀다.
FEATURE_LINE = re.compile(r"# 기능: (.+?)(?: \(([A-Z]+\d*)\))? · (F-\S+) · (T-\S+)")
CASE_LINE = re.compile(r"# 경우: (\S.*\s→\s.*\S)")


def read_map(text=None):
    """매핑의 표에서 기능 행을 읽는다.

    → [{"feature": ID, "name": 기능, "number": 검증 기준 번호 또는 None,
        "tests": [(테스트 ID, 함수 이름, 「경우 → 정답」)], "bad": [읽지 못한 글자]}]
    """
    if text is None:
        text = MAP_PATH.read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] == "기능 ID" or set(cells[0]) <= set("-: "):
            continue
        row = {"feature": cells[0], "name": "", "number": None, "tests": [], "bad": []}
        if len(cells) != 5:
            row["bad"].append(f"칸이 {len(cells)}개(5개여야 한다)")
        else:
            row["name"] = cells[1]
            row["number"] = None if cells[4] in ("", "없음") else cells[4].split()[-1]
            for part in filter(None, (part.strip() for part in cells[3].split("<br>"))):
                found = MAP_TEST.fullmatch(part)
                if found:
                    row["tests"].append(found.groups())
                else:
                    row["bad"].append(f"테스트 칸을 읽지 못함(ID → 이름 (경우 → 정답)): {part}")
        rows.append(row)
    return rows


def format_errors(rows):
    """ID 형식 · 중복 · 테스트 ID와 기능 ID의 짝."""
    errors, features, tests = [], set(), set()
    if not rows:
        errors.append("매핑에 기능 행이 없다")
    for row in rows:
        feature = row["feature"]
        errors += [f"{feature}: {bad}" for bad in row["bad"]]
        parent = FEATURE_ID.fullmatch(feature)
        if not parent:
            errors.append(f"기능 ID 형식이 틀림: {feature}")
        if feature in features:
            errors.append(f"기능 ID 중복: {feature}")
        features.add(feature)
        for test_id, _, _ in row["tests"]:
            child = TEST_ID.fullmatch(test_id)
            if not child:
                errors.append(f"테스트 ID 형식이 틀림: {test_id}")
            elif parent and child.group(1, 2) != parent.group(1, 2):
                errors.append(f"테스트 ID {test_id}가 기능 {feature}의 것이 아님")
            if test_id in tests:
                errors.append(f"테스트 ID 중복: {test_id}")
            tests.add(test_id)
    return errors


def parse_tests(source, app, file):
    """파일 내용에서 테스트 함수와 바로 위 주석 줄들 → [{"app", "file", "name", "comment"}]."""
    lines = source.splitlines()
    found = []
    for number, line in enumerate(lines):
        definition = TEST_DEF.match(line)
        if not definition:
            continue
        above = number - 1
        while above >= 0 and lines[above].strip().startswith("@"):
            above -= 1
        comment = []
        while above >= 0 and lines[above].strip().startswith("#"):
            comment.insert(0, lines[above].strip())
            above -= 1
        found.append({"app": app, "file": file, "name": definition.group(1), "comment": comment})
    return found


def scan_tests():
    """두 앱의 모든 테스트. ID 검사 파일(*_ids.py)은 뺀다."""
    found = []
    for app in TEST_APPS:
        for path in sorted((APP / app / "tests").glob("test_*.py")):
            if not path.stem.endswith("_ids"):
                found += parse_tests(path.read_text(encoding="utf-8"), app, path.stem)
    return found


def mismatch_errors(rows, tests, app, domains):
    """매핑과 테스트 주석이 어긋나는 곳. 매핑 → 코드는 domains의 행을, 코드 → 매핑은 app의 테스트를 본다."""
    errors = []
    mapped = {test_id: (row, name, case) for row in rows for test_id, name, case in row["tests"]}

    for test_id, (_, name, _) in mapped.items():
        parts = test_id.split("-")
        if len(parts) < 2 or parts[1] not in domains:
            continue
        same_name = [test for test in tests if test["name"] == name]
        if not same_name:
            errors.append(f"매핑의 {test_id} → {name}: 그런 테스트가 없음")
        elif not any(test_id in ANY_ID.findall(" ".join(test["comment"])) for test in same_name):
            errors.append(f"매핑의 {test_id} → {name}: 그 테스트 주석에 이 ID가 없음")

    seen = set()
    for test in tests:
        if test["app"] == app:
            errors += [f"{test['file']}.{test['name']}: {error}" for error in _comment_errors(test, mapped, seen)]
    return errors


def _comment_errors(test, mapped, seen):
    """테스트 하나의 주석 두 줄(기능 · 경우)이 형식에 맞고 매핑과 같은지. seen은 지금까지 나온 테스트 ID."""
    errors = [
        f"ID 형식이 틀림 {found}"
        for found in ANY_ID.findall(" ".join(test["comment"]))
        if not (FEATURE_ID.fullmatch(found) or TEST_ID.fullmatch(found))
    ]
    feature_lines = [line for line in test["comment"] if line.startswith("# 기능:")]
    case_lines = [line for line in test["comment"] if line.startswith("# 경우:")]
    feature_line = FEATURE_LINE.fullmatch(feature_lines[0]) if len(feature_lines) == 1 else None
    case_line = CASE_LINE.fullmatch(case_lines[0]) if len(case_lines) == 1 else None
    if not feature_line:
        errors.append("「# 기능: 기능 이름 (번호) · 기능 ID · 테스트 ID」 줄이 없거나 형식이 틀림")
    if not case_line:
        errors.append("「# 경우: 입력 → 정답」 줄이 없거나 형식이 틀림")
    if not feature_line:
        return errors

    name, number, feature, test_id = feature_line.groups()
    if test_id in seen:
        errors.append(f"테스트 ID 중복 {test_id}")
    seen.add(test_id)
    if test_id not in mapped:
        return errors + [f"{test_id}가 매핑에 없음"]

    row, mapped_name, case = mapped[test_id]
    if mapped_name != test["name"]:
        errors.append(f"{test_id}의 함수 이름이 매핑에서는 {mapped_name}")
    if feature != row["feature"]:
        errors.append(f"기능 ID {feature}가 매핑의 {row['feature']}와 다름")
    if name != row["name"]:
        errors.append(f"기능 이름이 매핑의 「{row['name']}」와 다름")
    if number != row["number"]:
        errors.append(f"검증 기준 번호 {number}가 매핑의 {row['number']}와 다름")
    if case_line and case_line.group(1) != case:
        errors.append(f"「경우」가 매핑의 ({case})와 다름")
    return errors
