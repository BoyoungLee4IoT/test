"""ID 검사(catalog): 매핑과 테스트 주석. 로직은 ids.py에 있고, 아래쪽은 그 로직의 자체 테스트다."""

from django.test import SimpleTestCase

from . import ids


class CatalogIdTests(SimpleTestCase):
    # 매핑의 ID 형식이 맞고 겹치지 않는다
    def test_id_format_and_duplicates(self):
        errors = ids.format_errors(ids.read_map())
        self.assertEqual(errors, [], "\n".join(errors))

    # 매핑과 catalog 테스트 주석이 어긋나지 않는다
    def test_map_matches_test_comments(self):
        errors = ids.mismatch_errors(ids.read_map(), ids.scan_tests(), "catalog", {"CATALOG", "PRICING", "COMMON"})
        self.assertEqual(errors, [], "\n".join(errors))


# 자체 테스트에 쓰는 맞는 짝: 매핑 한 행과 테스트 하나
ROW = (
    "| F-CATALOG-001 | 예시 기능 | `a.py:f` | T-CATALOG-001-FUNC-001 → `test_r1_example` (상품 1개(정가) → 「1개」) "
    "| CONTRACT-1 R1 |\n"
)
SOURCE = """
    # 기능: 예시 기능 (R1) · F-CATALOG-001 · T-CATALOG-001-FUNC-001
    # 경우: 상품 1개(정가) → 「1개」
    def test_r1_example(self):
        pass
"""


class IdCheckSelfTests(SimpleTestCase):
    def errors(self, row=ROW, source=SOURCE):
        rows = ids.read_map(row)
        tests = ids.parse_tests(source, "catalog", "test_1_features")
        return ids.format_errors(rows) + ids.mismatch_errors(rows, tests, "catalog", {"CATALOG", "COMMON"})

    def assert_caught(self, expected, row=ROW, source=SOURCE):
        errors = self.errors(row, source)
        self.assertTrue(any(expected in error for error in errors), f"「{expected}」를 잡지 못함: {errors}")

    # 맞는 짝은 통과한다
    def test_matching_pair_passes(self):
        self.assertEqual(self.errors(), [])

    # 번호가 없는 공통 기능은 괄호 없이 통과한다
    def test_feature_without_number_passes(self):
        row = ROW.replace("CONTRACT-1 R1", "없음")
        self.assertEqual(self.errors(row, SOURCE.replace(" (R1)", "")), [])

    # 테스트 칸이 빈 행은 건너뛴다
    def test_row_without_tests_passes(self):
        self.assertEqual(self.errors(ROW + "| F-CATALOG-002 | 아직 | `a.py:f` |  | CONTRACT-1 R2 |\n"), [])

    # ID 형식과 중복을 잡는다
    def test_catches_bad_format_and_duplicates(self):
        self.assert_caught("기능 ID 형식이 틀림", row=ROW.replace("F-CATALOG-001", "F-CATALOG-1"))
        self.assert_caught("기능 ID 중복", row=ROW + ROW)
        self.assert_caught("테스트 ID 중복", source=SOURCE + SOURCE.replace("test_r1_example", "test_r1_other"))

    # 주석의 ID가 매핑과 다르면 잡는다
    def test_catches_id_mismatch(self):
        self.assert_caught("매핑에 없음", source=SOURCE.replace("T-CATALOG-001-FUNC-001", "T-CATALOG-001-FUNC-002"))
        self.assert_caught("기능 ID F-CATALOG-009", source=SOURCE.replace("F-CATALOG-001", "F-CATALOG-009"))

    # 함수 이름이 매핑과 다르면 잡는다
    def test_catches_renamed_function(self):
        self.assert_caught("그런 테스트가 없음", source=SOURCE.replace("test_r1_example", "test_r1_renamed"))
        self.assert_caught("함수 이름이 매핑에서는", source=SOURCE.replace("test_r1_example", "test_r1_renamed"))

    # 기능 이름과 검증 기준 번호가 매핑과 다르면 잡는다
    def test_catches_name_and_number_mismatch(self):
        self.assert_caught("기능 이름이", source=SOURCE.replace("예시 기능", "다른 기능"))
        self.assert_caught("검증 기준 번호", source=SOURCE.replace("(R1)", "(R2)"))

    # 주석이 없거나 「경우」 줄이 없거나 매핑의 괄호와 다르면 잡는다
    def test_catches_missing_or_different_case(self):
        self.assert_caught("# 기능:", source="    def test_r1_example(self):\n        pass\n")
        without_case = SOURCE.replace("    # 경우: 상품 1개(정가) → 「1개」\n", "")
        self.assert_caught("「# 경우: 입력 → 정답」 줄이 없거나", source=without_case)
        self.assert_caught("「# 경우: 입력 → 정답」 줄이 없거나", source=SOURCE.replace(" → 「1개」", ""))
        self.assert_caught("「경우」가 매핑의", source=SOURCE.replace("「1개」", "「2개」"))
        self.assert_caught("테스트 칸을 읽지 못함", row=ROW.replace(" (상품 1개(정가) → 「1개」)", ""))
