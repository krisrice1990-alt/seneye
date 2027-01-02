import pathlib, unittest
R=pathlib.Path(__file__).resolve().parents[1]
JS=(R/"custom_components/seneye/frontend/seneye-card.js").read_text()
class V0550(unittest.TestCase):
 def test_version(self):
  self.assertIn('"version": "0.5.57"',(R/"custom_components/seneye/manifest.json").read_text())
 def test_slide_linear_all_looks(self):
  self.assertNotIn("slide-dial",JS); self.assertIn("bar scale assumes",JS)
 def test_heater_pieces(self):
  for s in ["heater_heating_entity","heater_alarm_low_entity","heater_alarm_high_entity","Heater target low temperature entity","heating-zone","thermostat gauge"]:
   self.assertIn(s,JS)
 def test_alert_low_blue(self):
  self.assertIn(".alert.low",JS); self.assertIn("alertKinds",JS)
 def test_no_website_reauth(self):
  c=(R/"custom_components/seneye/coordinator.py").read_text()
  self.assertNotIn('_start_reauth("website")',c)
  self.assertIn('_start_reauth("API")',c)
 def test_const_validators(self):
  c=(R/"custom_components/seneye/const.py").read_text()
  for s in ["validate_dashboard_heater_heating_entity","validate_dashboard_heater_alarm_low_entity","validate_dashboard_heater_alarm_high_entity"]:
   self.assertIn(s,c)
if __name__=="__main__": unittest.main()
