"""Offline regression for read-only movie retrieval validation."""
import unittest
from probe_movie_frames import metadata_size, paths

class MovieProbeTest(unittest.TestCase):
    def test_size(self):
        self.assertEqual(metadata_size({"leds_per_frame":210,"frames_number":100,"descriptor_type":"rgbw_raw"}),84000)
        for value in (0,True,100000000):
            with self.assertRaises(ValueError):
                metadata_size({"leds_per_frame":value,"frames_number":100,"descriptor_type":"rgbw_raw"})

    def test_current_only_with_verified_identity(self):
        movie={"id":3,"unique_id":"a"}
        self.assertEqual(len(list(paths(movie,{"id":3,"unique_id":"b"}))),3)
        self.assertIn("/xled/v1/led/movie/full",list(paths(movie,{"id":3,"unique_id":"a"})))
        with self.assertRaises(ValueError):
            list(paths({"id":"3"},{}))
