-- The rows that C-more's own import wrote for the records of sync_probe.records(), copied
-- from the EA_.mdb of the import run. sync_probe.py direct runs each line in one transaction.
-- Jet refuses some of these column names unbracketed, so every name is bracketed.
-- Tags: three DEV001 tags, one internal string, and Ctr Done moved from CT5 to CT6.
INSERT INTO [Tag] ([TagID], [DeviceID], [TagName], [Ref], [DataType], [DataCount], [Retentive], [MemoryType], [Address], [Bit], [Flag], [ArrayStart], [ArrayEnd]) VALUES (10020, 2, 'Sync Bit', 0, 0, 1, False, 'C', '100', 255, 255, 0, 0)
INSERT INTO [Tag] ([TagID], [DeviceID], [TagName], [Ref], [DataType], [DataCount], [Retentive], [MemoryType], [Address], [Bit], [Flag], [ArrayStart], [ArrayEnd]) VALUES (10021, 2, 'Sync S16', 0, 1, 1, False, 'DS', '100', 255, 255, 0, 0)
INSERT INTO [Tag] ([TagID], [DeviceID], [TagName], [Ref], [DataType], [DataCount], [Retentive], [MemoryType], [Address], [Bit], [Flag], [ArrayStart], [ArrayEnd]) VALUES (10022, 2, 'Sync F32', 0, 7, 1, False, 'DF', '100', 255, 255, 0, 0)
INSERT INTO [Tag] ([TagID], [DeviceID], [TagName], [Ref], [DataType], [DataCount], [Retentive], [MemoryType], [Address], [Bit], [Flag], [ArrayStart], [ArrayEnd]) VALUES (10023, 1, 'Sync Text', 0, 8, 10, False, '', '', 255, 255, 0, 0)
UPDATE [Tag] SET [Address] = '6' WHERE [TagName] = 'Ctr Done'
-- Messages: message 20 added, String1 of message 8 changed. String10 to String32 stay null.
INSERT INTO [Message] ([MsgID], [TextForeColor], [TextForeBlink], [TextBackColor], [TextBackBlink], [TextFontID], [TextSize], [Log], [LogWriteTo], [Sound], [SoundFile], [SoundRepeat], [String1], [String2], [String3], [String4], [String5], [String6], [String7], [String8], [String9]) VALUES (20, -16777216, False, -3750970, False, 0, 12, False, 0, False, '', 1, 'Sync message', 'Sync Nachricht', '', '', '', '', '', '', '')
UPDATE [Message] SET [String1] = 'Tank level LOW (sync)' WHERE [MsgID] = 8
-- Event 5: Sync Bit ON raises an alarm. Tag.Ref of Sync Bit stays 0.
INSERT INTO [Alarm] ([AlarmID], [Enable], [EventType], [EventID], [Action], [EventName]) VALUES (5, True, 0, 5, '0 5 1', 'Sync event')
INSERT INTO [AlarmEventTag] ([AlarmID], [Enable], [EventID], [TagID], [AlarmState], [UseExpr], [LimitMin], [LimitMax], [ExprString]) VALUES (5, True, 5, 10020, True, False, 0, 4294967295, '0')
INSERT INTO [AlarmActionAlarm] ([AlarmID], [ActionID], [Text1], [Text2], [Text3], [Text4], [Text5], [Text6], [Text7], [Text8], [Text9], [Text10], [Text11], [Text12], [Text13], [Text14], [Text15], [Text16], [Text17], [Text18], [Text19], [Text20], [Text21], [Text22], [Text23], [Text24], [Text25], [Text26], [Text27], [Text28], [Text29], [Text30], [Text31], [Text32], [Log], [Confirmation], [AlarmSave], [AlarmSaveTo], [AlarmDisplay], [AlarmTextColor], [AlarmBackColor], [AlarmTextBlink], [AlarmBackBlink]) VALUES (5, 5, 'Sync alarm', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', True, False, False, 0, True, -16777216, -3750970, False, False)
