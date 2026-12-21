import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modes.dashboard_blocks import ClockBlock, TextBlock, DeviceBlock


class BlockTests(unittest.TestCase):
    def test_sizes_and_mode(self):
        blocks = [ClockBlock({}), TextBlock({'title':'Note', 'text':'Buy milk\nPick up parcel'}),
                  DeviceBlock({'title':'Room', 'unit':'°C'})]
        blocks[2].update_data({'value':22.4})
        for block in blocks:
            for size in [(800,480), (386,150), (120,80), (80,140), (400,50), (1,1)]:
                with self.subTest(block=type(block).__name__, size=size):
                    image = block.render(*size)
                    self.assertEqual(image.size, size)
                    self.assertEqual(image.mode, '1')
                    if min(size) > 10:
                        self.assertIsNotNone(image.crop((1,1,size[0]-1,size[1]-1)).point(lambda p:255-p).getbbox())

    def test_values(self):
        block = DeviceBlock({'precision':1,'unit':'°C'})
        self.assertEqual(block._value_text(), 'Unavailable')
        block.update_data({'value':22.456})
        self.assertEqual(block._value_text(), '22.5 °C')
        block.update_data({'available':False})
        self.assertEqual(block._value_text(), 'Unavailable')
        block.clear_data()
        for value, expected in [(0,'0.0 °C'), (True,'ON'), (False,'OFF'), ('off','OFF'), ('unknown','Unavailable'), (float('nan'),'Unavailable'), (None,'Unavailable')]:
            block.update_data({'value':value})
            self.assertEqual(block._value_text(), expected)
        block.clear_data()
        block.update_data({'state':'on'})
        self.assertEqual(block._value_text(),'ON')

    def test_partial_update_and_copy(self):
        config = {'unit':'°C'}
        block = DeviceBlock(config)
        config['unit'] = 'bad'
        data = {'value':20, 'unit':'°C'}
        block.update_data(data)
        data['value'] = 999
        block.update_data({'value':21})
        self.assertEqual(block._value_text(),'21 °C')
        self.assertEqual(block.config['unit'],'°C')
        block.clear_data()
        self.assertEqual(block.data,{})

    def test_text_update(self):
        block = TextBlock({'text':'Old note'})
        old = block.render(200,100).tobytes()
        block.update_data({'text':'New note'})
        self.assertNotEqual(old,block.render(200,100).tobytes())
        block.clear_data()
        self.assertEqual(old,block.render(200,100).tobytes())

    def test_wrapped_text_stays_inside(self):
        block = TextBlock({'border':False,'text':'LongUnbrokenEntityName1234567890\nąęółćż źń gyp'})
        for w,h in [(80,140),(140,80),(400,50)]:
            image = block.render(w,h)
            ink = image.convert('L').point(lambda p:255-p).getbbox()
            self.assertIsNotNone(ink)
            _,_,box = block.create_image(w,h)
            self.assertTrue(ink[0]>=box[0] and ink[1]>=box[1] and ink[2]<=box[2] and ink[3]<=box[3], (ink,box))

    def test_invalid_inputs(self):
        for fn in [lambda: ClockBlock({'format':'bad'}),lambda: DeviceBlock({'precision':-1}),lambda: TextBlock({'border':'false'}),lambda: TextBlock([]),lambda: TextBlock({}).render(0,10),lambda: TextBlock({}).update_data([])]:
            with self.assertRaises((ValueError,TypeError)):
                fn()


if __name__ == '__main__':
    unittest.main()
