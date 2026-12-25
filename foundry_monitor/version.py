"""Generate the independent executable's Windows version resource."""
from pathlib import Path
import sys

from foundry_monitor import VERSION


def write(path):
    parts = tuple(int(value) for value in VERSION.split('.')) + (0,)
    content = f'''VSVersionInfo(
 ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, mask=0x3f, flags=0,
                  OS=0x40004, fileType=0x1, subtype=0x0, date=(0,0)),
 kids=[StringFileInfo([StringTable('040904B0', [
  StringStruct('CompanyName', 'The Proof Foundry'),
  StringStruct('FileDescription', 'Shadow State: Windows Process & System Inspector'),
  StringStruct('FileVersion', '{VERSION}.0'),
  StringStruct('InternalName', 'ShadowState'),
  StringStruct('OriginalFilename', 'ShadowState.exe'),
  StringStruct('ProductName', 'Shadow State'),
  StringStruct('ProductVersion', '{VERSION}.0')])]),
  VarFileInfo([VarStruct('Translation', [0x409,1200])])])
'''
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8')


if __name__ == '__main__':
    write(sys.argv[1])
