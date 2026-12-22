param([Parameter(Mandatory)][string]$Dll)
# Print the property IDs that one object DLL of the EA9 editor names, as a JSON list.
# If the DLL does not answer, print a JSON string that says why. This starts no EA-PGM.
# devtools/ea9_bindings.py runs it in the 32-bit PowerShell, because the DLLs are 32-bit.
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public static class ObjectDll {
  [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
  static extern IntPtr LoadLibraryEx(string path, IntPtr file, uint flags);
  [DllImport("kernel32", CharSet = CharSet.Ansi)]
  static extern IntPtr GetProcAddress(IntPtr module, string name);
  [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
  delegate int FindProperty(IntPtr obj, int index, ref ushort id);

  const uint LOAD_WITH_ALTERED_SEARCH_PATH = 8;  // Look for its other DLLs in its own folder.

  public static string Read(string path) {
    IntPtr module = LoadLibraryEx(path, IntPtr.Zero, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (module == IntPtr.Zero) return "\"error " + Marshal.GetLastWin32Error() + "\"";
    IntPtr address = GetProcAddress(module, "EZCTL_FindProperty");
    if (address == IntPtr.Zero) return "\"no EZCTL_FindProperty\"";
    var find = (FindProperty)Marshal.GetDelegateForFunctionPointer(address, typeof(FindProperty));
    var ids = new List<string>();
    ushort id = 0;
    for (int index = 0; index < 65535; index++) {
      int result = find(IntPtr.Zero, index, ref id);
      if (result == 0) ids.Add(id.ToString());
      else if (result != 1) return "[" + string.Join(",", ids.ToArray()) + "]";
    }
    return "\"the list has no end\"";
  }
}
'@
[ObjectDll]::Read($Dll)
