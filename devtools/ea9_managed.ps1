param(
    [Parameter(Mandatory)][string]$Folder,  # The folder of the EA9 editor.
    [string]$Kind,                          # An object type as an .eap9 file names it.
    [switch]$NoPassword                     # Build the tree without its password group.
)
# Without -Kind, print two lines of JSON from PPGLIB_Managed.dll. The first has the names of the
# property IDs. The second has the numbers that the editor's color picker accepts, and the
# choices of its Fill Effects picker.
# With -Kind, print two lines of JSON. The first is the name of the class that the editor uses
# for that type. The second has the nodes of the Property List tree that this class builds, and
# the exception that stopped it, or null. This starts no EA-PGM and opens no project.
# devtools/ea9_bindings.py runs it in the 32-bit PowerShell, because the DLLs are 32-bit.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
# The editor formats some labels, such as "0.5 Sec", with the culture of the thread.
[Threading.Thread]::CurrentThread.CurrentCulture = [Globalization.CultureInfo]::InvariantCulture
$env:PATH = "$Folder;$env:PATH"
$library = [Reflection.Assembly]::LoadFrom("$Folder\PPGLIB_Managed.dll")
$instance = [Reflection.BindingFlags]'Instance,Public,NonPublic'

if (-not $Kind) {
    $names = foreach ($field in $library.GetType('PPGLIB_Managed.ConstValue').GetFields()) {
        if ($field.IsLiteral -and $field.Name.StartsWith('DISPID_')) {
            , @($field.Name, [int]$field.GetRawConstantValue())
        }
    }
    ConvertTo-Json -Compress -InputObject @($names)

    # The picker ignores a number that it does not accept. A color is one byte.
    $type = $library.GetType('PPGLIB_Managed.UIColorPalette_SmallSelector', $true)
    $picker = [Activator]::CreateInstance($type)
    $noFill = $type.GetField('checkBox_NoFill', $instance).GetValue($picker)
    $colors = @(); $none = @()
    foreach ($number in 0..255) {
        $picker.ColorIndex = $number
        if ($picker.ColorIndex -ne $number) { continue }
        if ($noFill.Checked) { $none += $number } else { $colors += $number }
    }
    $type = $library.GetType('PPGLIB_Managed.UIColorPalette_SmallFillEffects', $true)
    $picker = [Activator]::CreateInstance($type)
    $list = $type.GetField('uiImageSelector_Dropdown', $instance).GetValue($picker)
    $effects = foreach ($item in $list.Elements) { , @([int]$item.Value.Data, $item.ItemText) }
    ConvertTo-Json -Compress -Depth 5 -InputObject @{
        colors = $colors; no_fill = $none; effects = @($effects)
    }
    exit
}

$propertyList = [Reflection.Assembly]::LoadFrom("$Folder\Manage_PropertyList.dll")
$types = @{}
foreach ($name in 'IntCombo', 'BoolToggle', 'NumericSpin', 'Text', 'LanguageText', 'Alignment',
    'Keypad', 'Tag', 'Color', 'Button', 'Numeric') {
    $types[$name] = $propertyList.GetType("Manage_PropertyList.PropertyElement_$name", $true)
}
$objDefine = $propertyList.GetType('Manage_PropertyList.ObjDefine', $true)
$tagGroup = $propertyList.GetType('Manage_PropertyList.PropertyElementGroup_TagAssociated', $true)
$formatAlignment = $library.GetType('PPGLIB_Managed.PrintFormat', $true).GetMethod('Format_Alignment')
# A Numeric element with this range type may not have been given a range yet.
$defaultRange = [Activator]::CreateInstance($types.Numeric).RangeDataType
# The elements of the groups whose limits the editor sets from the tag of the object.
$tagElements = New-Object 'Collections.Generic.HashSet[object]'

# The tree draws icons of this height. The editor sets it when it shows its grid.
$propertyList.GetType('Manage_PropertyList.UIPropertyGrid', $true).
    GetProperty('IconHeight_Static').SetValue($null, 16, $null)

function Get-RootCause($exception) {
    while ($exception.InnerException) { $exception = $exception.InnerException }
    $method = $exception.TargetSite
    $where = if ($method) { " in $($method.DeclaringType.Name).$($method.Name)" }
    "$($exception.GetType().Name)$where"
}

function Add-TagElement($parent) {
    foreach ($element in $parent.Children) {
        $null = $tagElements.Add($element)
        Add-TagElement $element
    }
}

# Return the choices of an alignment. In a mode with three choices, the editor gives each other
# value the label of one of the three. So a value is a choice if its label is the one that it has
# in the mode with all nine.
function Read-Alignment($mode) {
    $all = [Enum]::ToObject($mode.GetType(), 0)
    $enum = $types.Alignment.GetProperty('Value').PropertyType
    foreach ($value in [Enum]::GetValues($enum)) {
        $label = $formatAlignment.Invoke($null, @([int]$value, $mode))
        if ($label -ceq $formatAlignment.Invoke($null, @([int]$value, $all))) {
            , @([int]$value, $label)
        }
    }
}

function Read-Element($element, $path) {
    $node = [ordered]@{
        id = [int]$element.DispID; path = $path; index = $element.Index
        element = $element.GetType().Name -replace '^PropertyElement_?', ''
    }
    if ($types.IntCombo.IsInstanceOfType($element)) {
        $node.values = @(for ($i = 0; $i -lt $element.ValueList.Count; $i++) {
                , @($element.ValueList[$i], $element.TextList[$i])
            })
    }
    if ($types.BoolToggle.IsInstanceOfType($element)) {
        $texts = @($element.BoolFormat, '', '')
        $null = $types.BoolToggle.GetMethod('GetBoolString').Invoke($null, $texts)
        $node.values = @(@(0, $texts[2]), @(1, $texts[1]))
    }
    $spin = $types.NumericSpin.IsInstanceOfType($element)
    $numeric = $types.Numeric.IsInstanceOfType($element)
    if (($spin -or $numeric) -and $tagElements.Contains($element)) { $node.limits = 'tag' }
    elseif ($spin) { $node.min = $element.Min; $node.max = $element.Max }
    elseif ($numeric -and $element.RangeDataType -ne $defaultRange) {
        $range = @($element.RangeDataType)
        $node.range_type = "$range"
        $node.min = $managed.GetType().GetMethod('TagMinValue_Static').Invoke($null, $range)
        $node.max = $managed.GetType().GetMethod('TagMaxValue_Static').Invoke($null, $range)
    }
    if ($types.Text.IsInstanceOfType($element) -or $types.LanguageText.IsInstanceOfType($element)) {
        $node.max_length = $element.MaxLength
    }
    if ($types.Alignment.IsInstanceOfType($element)) {
        $node.mode = "$($element.Mode)"; $node.values = @(Read-Alignment $element.Mode)
    }
    if ($types.Keypad.IsInstanceOfType($element)) { $node.keypad = "$($element.KeypadType)" }
    if ($types.Tag.IsInstanceOfType($element)) {
        $node.tag_group = "$($element.SelectableTagGroup)"
        $node.tag_access = "$($element.SelectableTagIOType)"
    }
    if ($types.Color.IsInstanceOfType($element)) {
        $node.no_fill = $element.UseNoFill; $node.effect = [int]$element.DispID_Effect
    }
    if ($types.Button.IsInstanceOfType($element)) { $node.dialog = $true }
    $node
}

function Read-Tree($parent, $prefix) {
    foreach ($element in $parent.Children) {
        $path = $prefix + $element.Name
        Read-Element $element $path
        Read-Tree $element "$path/"
    }
}

# The constructor of ManagedLibrary looks for the host program, so this object skips it.
$managed = [Runtime.Serialization.FormatterServices]::GetUninitializedObject(
    $library.GetType('PPGLIB_Managed.ManagedLibrary', $true))
# Without this line PowerShell takes about two seconds longer to end.
[GC]::SuppressFinalize($managed)
$make = $objDefine.GetMethod('MakeObjDefine')
$info = [Activator]::CreateInstance($make.GetParameters()[1].ParameterType)
$info.ControlName = $Kind
$made = $make.Invoke($null, @($managed, $info))
ConvertTo-Json -Compress -InputObject $made.GetType().Name
[Console]::Out.Flush()

# With no object behind it, the class reads no property values while it builds its tree.
$define = $made.GetType().GetConstructors($instance)[0].Invoke(@($managed, $null))
# MakeObjDefine turns some groups off after it calls the constructor.
foreach ($name in 'DisplayFrame', 'Description', 'Visibility', 'Password') {
    $property = $objDefine.GetProperty("IsUse$name")
    $on = $property.GetValue($made, $null) -and -not ($NoPassword -and $name -eq 'Password')
    $property.GetSetMethod($true).Invoke($define, @($on))
}
$stopped = $null
try { $null = $made.GetType().GetMethod('LoadDefine', $instance).Invoke($define, $null) }
catch { $stopped = Get-RootCause $_.Exception }
foreach ($group in $objDefine.GetField('elementGroupList', $instance).GetValue($define)) {
    if ($tagGroup.IsInstanceOfType($group)) { Add-TagElement $group.RootElement }
}
$nodes = @(Read-Tree $define.RootElement '')
ConvertTo-Json -Compress -Depth 5 -InputObject @{ stopped = $stopped; nodes = $nodes }
