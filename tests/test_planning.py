"""Preview and processing use the same plan; detected media is not based on its name."""
import tempfile
import threading
import unittest
from pathlib import Path
from engine import Media, ProcessingError, describe_media, describe_plan, plan_media, probe, process
from test_release_regression import generate


class PlanTest(unittest.TestCase):
    def test_detected_type_and_dimensions(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'thumbnail.jpeg'
            generate(src,'-f','lavfi','-i','testsrc2=size=640x480','-frames:v','1','-q:v','2','-update','1')
            info=probe(src,threading.Event())
            self.assertIn('JPEG image',describe_media(info))
            self.assertIn('640 × 480',describe_media(info))
            plan=plan_media(info,19.5,'Smart')
            self.assertEqual(plan.kind,'copy')
            self.assertIn('unchanged copy',describe_plan(plan))
            with self.assertRaisesRegex(ProcessingError,'Images cannot be split'):
                plan_media(info,19.5,'Split')

    def test_preview_part_count_matches_real_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); src=base/'clip.mp4'
            generate(src,'-f','lavfi','-i','testsrc2=size=640x360:rate=24',
                     '-t','4','-c:v','libx264','-preset','ultrafast','-crf','15','-an')
            info=probe(src,threading.Event())
            self.assertIn('Video',describe_media(info))
            self.assertIn('640 × 360',describe_media(info))
            plan=plan_media(info,.2,'Smart')
            self.assertGreater(plan.parts,1)
            result=process(src,base/'out',.2,'Smart')
            self.assertEqual(len(result),plan.parts)
            self.assertTrue(all(p.stat().st_size<=200000 for p in result))

    def test_target_validation_and_clip_limit(self):
        info=Media(duration=7200,size=1_000_000_000,bitrate=3_000_000,audio=True)
        for bad in (float('nan'),float('inf'),0,1001):
            with self.assertRaises(ProcessingError): plan_media(info,bad,'Smart')
        with self.assertRaisesRegex(ProcessingError,'500 clips'):
            plan_media(info,.1,'Split')

if __name__=='__main__': unittest.main()
