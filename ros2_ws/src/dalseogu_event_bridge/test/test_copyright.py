from pathlib import Path


def test_package_has_license_declaration():
    package_xml = Path(__file__).parents[1] / 'package.xml'
    assert '<license>Apache-2.0</license>' in package_xml.read_text()
