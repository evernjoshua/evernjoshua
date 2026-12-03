'===============================================================================
' ChangeLinks - change external links 1 to 3 in one workbook, or in every
' workbook in a folder, using Excel's own Change Source (Workbook.ChangeLink),
' with the slow parts switched off so it works on very large files.
'
' How to use
'   1. Open a NEW, empty workbook (not one of the files to change).
'   2. Press Alt+F11, then File > Import File... and choose this .bas file
'      (or Insert > Module and paste this code).
'   3. Fill in the SETTINGS below.
'   4. Run ListLinks first (F5 with the cursor inside it) to see link 1, 2, 3.
'   5. Run ChangeLinksNow. A message shows what changed and how long it took.
'   6. Save this macro workbook as .xlsm somewhere else (not in the folder of
'      files you're changing) if you want to use it again.
'
' Why it's faster than Data > Edit Links > Change Source
'   * files are opened WITHOUT updating links (UpdateLinks:=0)
'   * calculation is set to manual, and no recalculation happens on save
'   * screen updating, events and pop-ups are switched off while it runs
'   * optionally, the new source files are opened first, so Excel reads the
'     linked values from memory instead of from disk
'===============================================================================
Option Explicit

'============================== SETTINGS =======================================

' A single workbook, or a folder (then every Excel file in it is changed).
Private Const TARGET As String = "C:\Reports\Budget.xlsx"

' New full path for each link (as numbered by ListLinks). "" = leave unchanged.
Private Const NEW_LINK_1 As String = "D:\New Folder\Sales 2026.xlsx"
Private Const NEW_LINK_2 As String = ""
Private Const NEW_LINK_3 As String = ""

' Optional, useful for a whole folder where the links may be in a different
' order in each file: part of the OLD path or file name to look for.
' "" = use the link number instead.  Example: "Sales 2025.xlsx"
Private Const OLD_LINK_1 As String = ""
Private Const OLD_LINK_2 As String = ""
Private Const OLD_LINK_3 As String = ""

' Open the new source files (read-only) before changing the links.
' Usually much faster for big files. Set False if the sources are huge too.
Private Const OPEN_SOURCES_FIRST As Boolean = True

' False = fastest: no full recalculation; the file is saved with calculation
'         set to Manual. Open it, press Ctrl+Alt+F9, and set Formulas >
'         Calculation Options back to Automatic.
' True  = recalculate everything before saving (slow on big files, but the
'         saved file is fully up to date and set to Automatic).
Private Const RECALC_BEFORE_SAVE As Boolean = False

' Keep a copy of each original as <file>.bak (then .bak2, .bak3 ...).
Private Const MAKE_BACKUP As Boolean = True

'==============================================================================


Private Const LINK_COUNT As Long = 3


'--- Show the external links of the target file(s), numbered 1, 2, 3 ...
Public Sub ListLinks()
    Dim files As Collection, f As Variant, wb As Workbook
    Dim links As Variant, i As Long, msg As String

    Set files = TargetFiles(TARGET)
    If files.Count = 0 Then
        MsgBox "No Excel files found at:" & vbCrLf & TARGET, vbExclamation
        Exit Sub
    End If

    SpeedUp True
    On Error GoTo Failed
    For Each f In files
        Application.StatusBar = "Reading links in " & f & " ..."
        Set wb = Workbooks.Open(Filename:=CStr(f), UpdateLinks:=0, ReadOnly:=True, _
                                AddToMru:=False, IgnoreReadOnlyRecommended:=True)
        links = wb.LinkSources(xlExcelLinks)
        msg = msg & wb.Name & vbCrLf
        If IsEmpty(links) Then
            msg = msg & "    (no external links)" & vbCrLf
        Else
            For i = LBound(links) To UBound(links)
                msg = msg & "    Link " & (i - LBound(links) + 1) & ": " & links(i) & vbCrLf
            Next i
        End If
        wb.Close SaveChanges:=False
        Set wb = Nothing
    Next f

Finish:
    SpeedUp False
    Debug.Print msg
    MsgBox msg, vbInformation, "External links"
    Exit Sub

Failed:
    msg = msg & "ERROR: " & Err.Description & vbCrLf
    If Not wb Is Nothing Then wb.Close SaveChanges:=False
    Resume Finish
End Sub


'--- Change links 1 to 3 in the target file(s)
Public Sub ChangeLinksNow()
    Dim files As Collection, f As Variant, report As String, started As Double

    Set files = TargetFiles(TARGET)
    If files.Count = 0 Then
        MsgBox "No Excel files found at:" & vbCrLf & TARGET, vbExclamation
        Exit Sub
    End If
    If Len(NEW_LINK_1 & NEW_LINK_2 & NEW_LINK_3) = 0 Then
        MsgBox "Fill in NEW_LINK_1, NEW_LINK_2 or NEW_LINK_3 in the settings first.", vbExclamation
        Exit Sub
    End If
    If MsgBox("Change links in " & files.Count & " file(s)?" & vbCrLf & vbCrLf & _
              "Make sure these files are closed in Excel.", vbOKCancel + vbQuestion) <> vbOK Then Exit Sub

    started = Timer
    SpeedUp True
    For Each f In files
        report = report & ProcessFile(CStr(f)) & vbCrLf
    Next f
    SpeedUp False

    report = report & "Time: " & Format(ElapsedMinutes(started), "0.0") & " min"
    If Not RECALC_BEFORE_SAVE Then
        report = report & vbCrLf & vbCrLf & "Files were saved without recalculating. When you open one, " & _
                 "press Ctrl+Alt+F9, then set Formulas > Calculation Options to Automatic."
    End If
    Debug.Print report
    MsgBox report, vbInformation, "Change links"
End Sub


'--- Change the links in one workbook. Returns a line of text for the report.
Private Function ProcessFile(ByVal path As String) As String
    Dim wb As Workbook, links As Variant, sources As New Collection
    Dim newPath(1 To LINK_COUNT) As String, oldText(1 To LINK_COUNT) As String
    Dim oldName(1 To LINK_COUNT) As String
    Dim i As Long, n As Long, changed As Long, result As String, started As Double

    newPath(1) = NEW_LINK_1: newPath(2) = NEW_LINK_2: newPath(3) = NEW_LINK_3
    oldText(1) = OLD_LINK_1: oldText(2) = OLD_LINK_2: oldText(3) = OLD_LINK_3
    started = Timer
    result = Mid$(path, InStrRev(path, "\") + 1) & ":"

    On Error GoTo Failed

    Application.StatusBar = "Opening " & path & " ..."
    If MAKE_BACKUP Then FileCopy path, BackupName(path)
    Set wb = Workbooks.Open(Filename:=path, UpdateLinks:=0, ReadOnly:=False, _
                            AddToMru:=False, IgnoreReadOnlyRecommended:=True)
    If wb.ReadOnly Then
        wb.Close SaveChanges:=False
        ProcessFile = result & " SKIPPED - opened read-only (is it open somewhere else?)"
        Exit Function
    End If

    links = wb.LinkSources(xlExcelLinks)
    If IsEmpty(links) Then
        wb.Close SaveChanges:=False
        ProcessFile = result & " no external links, nothing changed"
        Exit Function
    End If

    ' Work out every old link name first: ChangeLink changes the list.
    For i = 1 To LINK_COUNT
        If Len(newPath(i)) > 0 Then
            If Len(oldText(i)) > 0 Then
                oldName(i) = FindLink(links, oldText(i))
            Else
                n = LBound(links) + i - 1
                If n <= UBound(links) Then oldName(i) = links(n)
            End If
            If Len(oldName(i)) = 0 Then
                result = result & vbCrLf & "    link " & i & ": not found, skipped"
            End If
        End If
    Next i

    For i = 1 To LINK_COUNT
        If Len(oldName(i)) > 0 Then
            If StrComp(oldName(i), newPath(i), vbTextCompare) = 0 Then
                result = result & vbCrLf & "    link " & i & ": already points there"
            ElseIf Not FileExists(newPath(i)) Then
                result = result & vbCrLf & "    link " & i & ": new file not found, skipped: " & newPath(i)
            Else
                If OPEN_SOURCES_FIRST Then OpenSource newPath(i), sources
                Application.StatusBar = "Changing link " & i & " in " & wb.Name & " ..."
                wb.ChangeLink Name:=oldName(i), NewName:=newPath(i), Type:=xlLinkTypeExcelLinks
                changed = changed + 1
                result = result & vbCrLf & "    link " & i & ": " & oldName(i) & vbCrLf & _
                         "         -> " & newPath(i)
            End If
        End If
    Next i

    If changed > 0 Then
        If RECALC_BEFORE_SAVE Then
            Application.StatusBar = "Recalculating " & wb.Name & " ..."
            Application.CalculateFull
        End If
        Application.StatusBar = "Saving " & wb.Name & " ..."
        wb.Save
    End If
    wb.Close SaveChanges:=False
    Set wb = Nothing
    CloseSources sources

    ProcessFile = result & vbCrLf & "    " & changed & " link(s) changed, " & _
                  Format(ElapsedMinutes(started), "0.0") & " min"
    Exit Function

Failed:
    result = result & vbCrLf & "    ERROR: " & Err.Description & " - this file was NOT saved."
    On Error Resume Next
    If Not wb Is Nothing Then wb.Close SaveChanges:=False
    CloseSources sources
    ProcessFile = result
End Function


'--- Helpers -----------------------------------------------------------------

Private Sub SpeedUp(ByVal turnOn As Boolean)
    Static savedCalc As Long, savedCalcBeforeSave As Boolean, saved As Boolean
    On Error Resume Next
    With Application
        If turnOn Then
            If Not saved Then
                savedCalc = .Calculation
                savedCalcBeforeSave = .CalculateBeforeSave
                saved = True
            End If
            .ScreenUpdating = False
            .EnableEvents = False
            .DisplayAlerts = False
            .AskToUpdateLinks = False
            .Calculation = xlCalculationManual
            If Not RECALC_BEFORE_SAVE Then .CalculateBeforeSave = False
        Else
            .CalculateBeforeSave = savedCalcBeforeSave
            .Calculation = savedCalc      ' safe: the big files are closed by now
            .AskToUpdateLinks = True
            .DisplayAlerts = True
            .EnableEvents = True
            .ScreenUpdating = True
            .StatusBar = False
            saved = False
        End If
    End With
End Sub

Private Function TargetFiles(ByVal location As String) As Collection
    Dim files As New Collection, folder As String, fname As String
    If Right$(location, 1) = "\" Then location = Left$(location, Len(location) - 1)
    On Error Resume Next
    If (GetAttr(location) And vbDirectory) = vbDirectory Then
        If Err.Number = 0 Then
            On Error GoTo 0
            folder = location & "\"
            fname = Dir(folder & "*.xls*")
            Do While Len(fname) > 0
                If IsWorkbookFile(folder & fname) Then files.Add folder & fname
                fname = Dir()
            Loop
            Set TargetFiles = files
            Exit Function
        End If
    End If
    Err.Clear
    On Error GoTo 0
    If FileExists(location) Then files.Add location
    Set TargetFiles = files
End Function

Private Function IsWorkbookFile(ByVal path As String) As Boolean
    Dim fname As String, ext As String
    fname = Mid$(path, InStrRev(path, "\") + 1)
    ext = LCase$(Mid$(fname, InStrRev(fname, ".") + 1))
    IsWorkbookFile = Left$(fname, 2) <> "~$" _
        And (ext = "xlsx" Or ext = "xlsm" Or ext = "xlsb" Or ext = "xls") _
        And StrComp(path, ThisWorkbook.FullName, vbTextCompare) <> 0
End Function

Private Function FindLink(ByVal links As Variant, ByVal text As String) As String
    Dim i As Long
    For i = LBound(links) To UBound(links)
        If InStr(1, links(i), text, vbTextCompare) > 0 Then
            FindLink = links(i)
            Exit Function
        End If
    Next i
End Function

Private Function FileExists(ByVal path As String) As Boolean
    On Error Resume Next
    If LCase$(Left$(path, 4)) = "http" Then
        FileExists = True          ' web addresses can't be checked here; let Excel try
    Else
        FileExists = Len(Dir(path)) > 0
    End If
End Function

Private Sub OpenSource(ByVal path As String, ByVal sources As Collection)
    Dim fname As String, wb As Workbook
    fname = Mid$(path, InStrRev(path, "\") + 1)
    On Error Resume Next
    Set wb = Workbooks(fname)                ' already open?
    On Error GoTo 0
    If wb Is Nothing Then
        Application.StatusBar = "Opening source " & path & " ..."
        Set wb = Workbooks.Open(Filename:=path, UpdateLinks:=0, ReadOnly:=True, AddToMru:=False)
        sources.Add wb
    End If
End Sub

Private Sub CloseSources(ByVal sources As Collection)
    Dim wb As Variant
    On Error Resume Next
    For Each wb In sources
        wb.Close SaveChanges:=False
    Next wb
    Do While sources.Count > 0
        sources.Remove 1
    Loop
End Sub

Private Function BackupName(ByVal path As String) As String
    Dim fname As String, i As Long
    fname = path & ".bak"
    i = 2
    Do While Len(Dir(fname)) > 0
        fname = path & ".bak" & i
        i = i + 1
    Loop
    BackupName = fname
End Function

Private Function ElapsedMinutes(ByVal started As Double) As Double
    Dim secs As Double
    secs = Timer - started
    If secs < 0 Then secs = secs + 86400     ' ran past midnight
    ElapsedMinutes = secs / 60
End Function
