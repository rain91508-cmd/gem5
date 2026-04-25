import re

line1 = "                   _microIdx, _elen, _vlen)"
line2 = "        (field * numMicroops)])"
cont_line_pat = re.compile(r"^\s{8,}[\w_,\s()]+$")
print("Testing line1:", repr(line1))
print("cont_line_pat.match(line1):", cont_line_pat.match(line1))
print("Testing line2:", repr(line2))
print("cont_line_pat.match(line2):", cont_line_pat.match(line2))
# try with * and ] included
cont_line_pat3 = re.compile(r"^\s{8,}[\w_,\s()*\]]+$")
print("cont_line_pat3.match(line2):", cont_line_pat3.match(line2))
