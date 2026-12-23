"""ID 검사(reservations): 매핑과 테스트 주석의 ID. 로직은 catalog/tests/ids.py에 있다."""

from django.test import SimpleTestCase

from catalog.tests import ids


class ReservationIdTests(SimpleTestCase):
    # 매핑의 ID 형식이 맞고 겹치지 않는다
    def test_id_format_and_duplicates(self):
        errors = ids.format_errors(ids.read_map())
        self.assertEqual(errors, [], "\n".join(errors))

    # 매핑과 reservations 테스트 주석의 ID가 어긋나지 않는다
    def test_map_matches_test_comments(self):
        errors = ids.mismatch_errors(ids.read_map(), ids.scan_tests(), "reservations", {"PICKUP"})
        self.assertEqual(errors, [], "\n".join(errors))
