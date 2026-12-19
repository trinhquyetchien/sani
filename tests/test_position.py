"""Guard launcher placement against GTK and XWayland scaling differences."""

import unittest

from quick_translate import launcher_position


class PositionTests(unittest.TestCase):
    def test_centers_using_x_server_window_width(self):
        screen = "3840 2400\n"
        window = "X=0\nY=0\nWIDTH=1200\nHEIGHT=123\nSCREEN=0\n"
        self.assertEqual(launcher_position(screen, window), (1320, 600))


if __name__ == "__main__":
    unittest.main()
