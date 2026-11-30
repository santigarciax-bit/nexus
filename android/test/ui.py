"""Print the centre of a control from a uiautomator dump:  ui.py dump.xml edit|connect"""
import re, sys
import xml.etree.ElementTree as ET

tree = ET.parse(sys.argv[1])
want = sys.argv[2]
for n in tree.iter("node"):
    cls, text = n.get("class", ""), n.get("text", "")
    if (want == "edit" and cls.endswith("EditText")) or (want == "connect" and text == "Connect"):
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds")))
        print((x1 + x2) // 2, (y1 + y2) // 2)
        sys.exit(0)
print("not found", file=sys.stderr)
sys.exit(1)
