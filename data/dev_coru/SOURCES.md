# Dev set: Egyptian receipts for prompt tuning
Source: https://huggingface.co/datasets/abdoelsayed/CORU (ReceiptSense, Abdellatif et al. 2024, arXiv:2406.04493), file Receipt/val.zip, folder val/images/.
Revision: b032b74f26346da8c4c090d37079b51adbadcb6d (same pin as data/real_coru).
License: card metadata says cc-by-4.0 (README body also mentions MIT). PII-redacted version.
These 16 receipts are not the 17 in data/real_coru (that set is QA/test.zip). Do not tune on data/real_coru.
All JSON ground truth is HAND-LABELED from the image.
Fields listed in `_unlabeled_fields` were not confidently labelable and are skipped by the labeled and strict scorers.
Currency is null when no currency word or symbol is printed. That null is labeled, not skipped.
Images are not committed. Download them with scripts/fetch_dev_coru.py.
Mapping (our name -> path inside Receipt/val.zip):
dev_0001d357.jpg -> val/images/0001d357-1c61-4991-a14d-c74b932715a5.jpg
dev_0a9e1f65.jpg -> val/images/0a9e1f65-1b80-46ef-8e11-de8aa60ff0cd.jpg
dev_0b52af50.jpg -> val/images/0b52af50-23d7-4c9a-bbe8-b29c789036a9.jpg
dev_0ce0a5dc.jpg -> val/images/0ce0a5dc-01ca-4638-aea1-dd34e84a47fb.jpg
dev_0d3b45e8.jpg -> val/images/0d3b45e8-4536-425e-9812-19809f2debe0.jpg
dev_0dcfd88f.jpg -> val/images/0dcfd88f-aa73-450a-8411-01269e36c375.jpg
dev_0dfc8bd4.jpg -> val/images/0dfc8bd4-69b6-4ce4-a872-d7fb5b9eee39.jpg
dev_0e11904d.jpg -> val/images/0e11904d-1054-40e6-8d35-78f3791d146b.jpg
dev_0e57d2da.jpg -> val/images/0e57d2da-f5c8-4224-9d89-40a300858629.jpg
dev_0e82c06a.jpg -> val/images/0e82c06a-de9c-4169-92d7-aee17063bd80.jpg
dev_0f5035e2.jpg -> val/images/0f5035e2-eddb-41d0-90f5-261e83624bc0.jpg
dev_0fa9aa97.jpg -> val/images/0fa9aa97-e6bf-4a96-aa8c-9e6b116007e7.jpg
dev_0fce0f98.jpg -> val/images/0fce0f98-a62e-41dd-9b5c-58fcfdbf0a2f.jpg
dev_1a746f47.jpg -> val/images/1a746f47-ae12-4dd1-ad0f-423d0fb9e3ff.jpg
dev_1ae9b2b8.jpg -> val/images/1ae9b2b8-8d50-4095-b9da-1d0941e11bdd.jpg
dev_1bef39ee.jpg -> val/images/1bef39ee-e4ed-4cca-9a15-42b0a0a7e55c.jpg
