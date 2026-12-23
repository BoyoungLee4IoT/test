"""문제 3 픽업 예약 — 재현 테스트. 고치기 전에는 실패하고 고친 뒤 통과한다. 기대값은 업무 규칙(docs/rules-3.md)으로 정한 값이다.

지금 = 2026-12-01(화) 14:00(서울)로 고정한다. 본점은 월요일 휴무, 호두 깜빠뉴의 본점 하루 한도는 12개다.
"""

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation

from .flow import at, frozen_now, make_pickup_store, reserve, saved_counts

NOW = "2026-12-01 14:00"
DONE = r"^예약 완료: 확인 번호 P\d{5}$"
MSG_CLOSED = "선택한 날(월요일)은 본점 휴무일입니다."


class PickupProblemTests(TestCase):
    def setUp(self):
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        self.walnut = make_product("호두 깜빠뉴", make_category(), slug="walnut-campagne")
        DailyCapacity.objects.create(store=self.store, product=self.walnut, daily_limit=12)

    def assert_result(self, when, quantity, expected, store=None):
        """지금을 고정하고 예약을 보내 결과 문구와 늘어난 저장 수를 확인한다. expected가 None이면 접수."""
        before = saved_counts()
        with frozen_now(NOW):
            result = reserve(self.client, store or self.store, "walnut-campagne", quantity, *when.split(" "))
        added = {key: saved_counts()[key] - before[key] for key in before}
        if expected is None:
            self.assertRegex(result["message"], DONE)
            self.assertEqual(added, {"reservations": 1, "notifications": 1})
        else:
            self.assertEqual(result["message"], expected)
            self.assertEqual(added, {"reservations": 0, "notifications": 0})

    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    # 경우: 본점 월 12-07 11:00 · 일 12-06 11:00 · 월 07:59 · 월 11개 · 8일 뒤를 넘은 월 12-14 · 일 19:31 · 일요일 휴무 강남점의 일 12-06 → 본점 휴무 안내 · 예약 완료 · 본점 휴무 안내 · 수량 안내 · 날짜 범위 안내 · 영업시간 안내 · 「선택한 날(일요일)은 강남점 휴무일입니다.」
    def test_c1_closed_weekday_is_rejected_and_other_days_accepted(self):
        gangnam = make_pickup_store("강남점", opens=8, closes=20, closed_weekday=6)
        rows = [  # (픽업, 수량, 매장, 기대 안내 — None이면 접수)
            ("2026-12-07 11:00", 2, self.store, MSG_CLOSED),
            ("2026-12-06 11:00", 2, self.store, None),
            ("2026-12-07 07:59", 2, self.store, MSG_CLOSED),
            ("2026-12-07 11:00", 11, self.store, "한 번에 1~10개까지 예약할 수 있습니다."),
            ("2026-12-14 11:00", 2, self.store, "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."),
            ("2026-12-06 19:31", 2, self.store, "픽업 시각은 08:00~19:30 사이여야 합니다."),
            ("2026-12-06 11:00", 2, gangnam, "선택한 날(일요일)은 강남점 휴무일입니다."),
        ]
        for when, quantity, store, expected in rows:
            with self.subTest(when=when, quantity=quantity, store=store.name):
                Reservation.objects.all().delete()  # Given
                self.assert_result(when, quantity, expected, store)  # When · Then

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    # 경우: 12-02 11:00에 10개 뒤 12:00에 3개 · 11:00에 10개 뒤 12:00에 2개 · 08:00에 10개 뒤 12:00에 3개 · 12-03에 10개 뒤 12-02에 10개 → 「남은 수량 2개」 · 예약 완료 · 「남은 수량 2개」 · 예약 완료
    def test_c2_daily_limit_counts_every_time_of_the_day(self):
        over = "선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 2개)."
        rows = [  # (먼저 있던 10개의 일시, 이번 수량, 기대 안내 — None이면 접수)
            ("2026-12-02 11:00", 3, over),
            ("2026-12-02 11:00", 2, None),
            ("2026-12-02 08:00", 3, over),
            ("2026-12-03 11:00", 10, None),
        ]
        for prior, quantity, expected in rows:
            with self.subTest(prior=prior, quantity=quantity):
                Reservation.objects.all().delete()  # Given
                Reservation.objects.create(store=self.store, product=self.walnut, quantity=10,
                                           pickup_at=at(prior), created_at=at(NOW))
                self.assert_result("2026-12-02 12:00", quantity, expected)  # When · Then
