"""
검증 단계의 오탐·누락 회귀 테스트 (2026-W52 에서 발견).

실행: python -m unittest discover tests
"""
import unittest

from agents.validation_agent import PRODUCT_CHARS, _product_text
from tools.quality.insight_checks import _brand_mentioned, _norm


class BrandMentionTest(unittest.TestCase):

    def hit(self, brand, caption):
        return _brand_mentioned(brand, _norm(caption))

    def test_separator_differences_are_the_same_brand(self):
        self.assertTrue(self.hit("olive_young", "Oliveyoung Awards 2026 Review"))
        self.assertTrue(self.hit("sephora_collection", "@Sephora Collection jelly toner pads"))
        self.assertTrue(self.hit("dr_althea", "Dr.Althea 345 Relief Cream"))
        self.assertTrue(self.hit("Quench Botanics", "https://www.quenchbotanics.com/cdn/shop"))

    def test_absent_brand_still_fails(self):
        self.assertFalse(self.hit("COSRX", "Anua collagen patches"))
        self.assertFalse(self.hit("dr_althea", "Dr. Jart cream and althea root"))

    def test_joined_match_keeps_word_boundary(self):
        self.assertFalse(self.hit("so_me", "awesome serum"))
        self.assertFalse(self.hit("so_me", "something new"))

    def test_partial_match_of_non_latin_name_is_rejected(self):
        self.assertFalse(self.hit("브랜드 a", "a toner"))
        self.assertTrue(self.hit("브랜드 a", "신상 브랜드 A 토너"))


class ProductTextTest(unittest.TestCase):

    def test_json_list_and_plain_text(self):
        self.assertEqual(_product_text('["collagen", "pha"]', 8), "collagen, pha")
        self.assertEqual(_product_text("Contains PDRN.\nHelps  elasticity.", 8), "Contains PDRN. Helps elasticity.")

    def test_empty_and_long(self):
        for v in (None, "", "[]"):
            self.assertEqual(_product_text(v, 8), "")
        self.assertEqual(len(_product_text("a" * 5000, 8)), PRODUCT_CHARS)


if __name__ == "__main__":
    unittest.main()
