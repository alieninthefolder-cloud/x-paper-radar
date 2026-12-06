import unittest

from x_paper_radar.render_cmd import slugify


class SlugTests(unittest.TestCase):
    def test_short_title_keeps_words(self) -> None:
        self.assertEqual(slugify("Widget Models", "2401.00001"), "widget-models")

    def test_cuts_at_a_word_boundary_within_60_chars(self) -> None:
        title = "Models of Widget Agents for Long Horizon Tasks in the Wild Today"
        slug = slugify(title, "2401.00001")
        self.assertEqual(slug, "models-of-widget-agents-for-long-horizon-tasks-in-the-wild")
        self.assertLessEqual(len(slug), 60)
        self.assertFalse(slug.endswith("-"))

    def test_exact_hyphen_boundary_drops_the_trailing_hyphen(self) -> None:
        slug = slugify(" ".join(["Abcde"] * 11), "2401.00001")
        self.assertEqual(slug, ("abcde-" * 9) + "abcde")
        self.assertEqual(len(slug), 59)
        self.assertFalse(slug.endswith("-"))

    def test_hyphen_just_past_the_limit_keeps_the_full_word(self) -> None:
        self.assertEqual(slugify(("A" * 60) + " Extra", "2401.00001"), "a" * 60)
        self.assertFalse(slugify(("A" * 60) + " Extra", "2401.00001").endswith("-"))

    def test_one_long_word_stops_at_60(self) -> None:
        slug = slugify("A" * 70, "2401.00001")
        self.assertEqual(slug, "a" * 60)
        self.assertFalse(slug.endswith("-"))

    def test_non_ascii_title_falls_back_to_the_id(self) -> None:
        self.assertEqual(slugify("위젯 모델", "2401.00001"), "2401-00001")
        self.assertEqual(slugify("", "2401.00001"), "2401-00001")
        self.assertEqual(slugify("...", ""), "paper")
