import unittest
from app import build_map_layers

class MapScopeTest(unittest.TestCase):
    def layers(self, aqhi):
        return build_map_layers({'aqhi_stations':[{'station':'Tuen Mun','aqhi':aqhi}]}, {}, {},
                                {'hospitals':[{'name':'屯門醫院','minutes':300}]})

    def test_hospital_alert_stays_local(self):
        data=self.layers(3)
        self.assertTrue(next(m for m in data['markers'] if m['name']=='屯門醫院')['anomaly'])
        self.assertFalse(data['districts']['屯門區']['anomaly'])

    def test_air_alert_is_independent(self):
        self.assertTrue(self.layers(7)['districts']['屯門區']['anomaly'])
        self.assertFalse(self.layers(None)['districts']['屯門區']['anomaly'])
