import win32com.client, pythoncom
pythoncom.CoInitialize()
sw = win32com.client.Dispatch("SldWorks.Application")
sw.Visible = True
null = win32com.client.VARIANT(pythoncom.VT_DISPATCH, None)

def new_part():
    return sw.NewDocument(sw.GetUserPreferenceStringValue(8), 0, 0, 0)

model = sw.ActiveDoc or new_part()