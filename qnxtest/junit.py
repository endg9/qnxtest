"""JUnit XML writer (CI verdict format).

Produces a standard ``<testsuites>`` document from parsed TAP results
so CI systems (GitHub Actions, Jenkins, ...) can show per-test verdicts.
Standard library only.
"""

import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape


def _testcase_element(parent, suite_name, test, binary):
    name = test.name or ("test %d" % test.number)
    tc = ET.SubElement(parent, "testcase")
    tc.set("classname", "%s.%s" % (suite_name, binary))
    tc.set("name", name)
    if test.skipped:
        sk = ET.SubElement(tc, "skipped")
        if test.reason:
            sk.set("message", test.reason)
    elif not test.passed:
        fail = ET.SubElement(tc, "failure")
        fail.set("message", "test failed: %s" % name)
        fail.text = "not ok %d - %s" % (test.number, name)
    return tc


def build_junit(suites, suite_name="qnxtest"):
    """Build a JUnit XML string.

    ``suites`` is a list of ``(binary_name, TapResult)`` pairs.
    """
    root = ET.Element("testsuites")
    total_tests = total_failures = total_skipped = total_errors = 0
    for binary, result in suites:
        suite = ET.SubElement(root, "testsuite")
        suite.set("name", "%s.%s" % (suite_name, binary))
        suite.set("tests", str(result.total))
        suite.set("failures", str(result.failed))
        suite.set("skipped", str(result.skipped))
        suite.set("errors", str(len(result.parse_errors)))
        if result.bail_out:
            err = ET.SubElement(suite, "error")
            err.set("message", "Bail out! %s" % result.bail_out)
        for test in result.tests:
            _testcase_element(suite, suite_name, test, binary)
        total_tests += result.total
        total_failures += result.failed
        total_skipped += result.skipped
        total_errors += len(result.parse_errors)
    root.set("tests", str(total_tests))
    root.set("failures", str(total_failures))
    root.set("skipped", str(total_skipped))
    root.set("errors", str(total_errors))
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def write_junit(path, suites, suite_name="qnxtest"):
    """Write JUnit XML to ``path`` and return the XML string."""
    xml = build_junit(suites, suite_name=suite_name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(xml)
        fh.write("\n")
    return xml


def validate_junit(xml_text):
    """Return True iff ``xml_text`` parses as a JUnit document."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return False
    return root.tag == "testsuites"
