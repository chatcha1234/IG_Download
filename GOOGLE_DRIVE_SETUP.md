# Google Drive Upload Setup

## 1. Create Google Service Account

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing one
3. Enable Google Drive API:
   - Go to "APIs & Services" > "Library"
   - Search for "Google Drive API" and enable it
4. Create Service Account:
   - Go to "IAM & Admin" > "Service Accounts"
   - Click "Create Service Account"
   - Give it a name (e.g., "instagram-uploader")
   - Click "Create and Continue"
   - Skip granting roles (we'll set permissions manually)
   - Click "Done"
5. Create Service Account Key:
   - Click on the service account you just created
   - Go to "Keys" tab
   - Click "Add Key" > "Create new key"
   - Choose "JSON" and click "Create"
   - Save the JSON file securely (this is your `--service-account` file)

## 2. Share Google Drive Folder

1. Create a folder in Google Drive where you want to store images
2. Right-click the folder > "Share"
3. Share with the service account email:
   - Copy the email from your service account JSON file (`client_email` field)
   - Share the folder with this email and give "Editor" permissions
4. Get the folder ID:
   - Open the shared folder in Google Drive
   - The folder ID is the last part of the URL:
     `https://drive.google.com/drive/folders/FOLDER_ID_HERE`

## 3. Install Dependencies

```bash
pip install google-api-python-client google-auth google-auth-oauthlib
```

## 4. Upload Images

### Basic Upload (to root of Drive)
```bash
python gdrive_uploader.py --service-account path/to/credentials.json --downloads-dir downloads
```

### Upload to Specific Folder
```bash
python gdrive_uploader.py \
    --service-account path/to/credentials.json \
    --downloads-dir downloads \
    --parent-folder-id FOLDER_ID_HERE
```

### Dry Run (preview what would be uploaded)
```bash
python gdrive_uploader.py \
    --service-account path/to/credentials.json \
    --downloads-dir downloads \
    --parent-folder-id FOLDER_ID_HERE \
    --dry-run
```

### Overwrite Existing Files
```bash
python gdrive_uploader.py \
    --service-account path/to/credentials.json \
    --downloads-dir downloads \
    --parent-folder-id FOLDER_ID_HERE \
    --overwrite
```

## Folder Structure

The uploader creates this structure in Google Drive:
```
Parent Folder (if specified)
├── account1/
│   ├── 2025-03-15_ABCDE_01.jpg
│   ├── 2025-03-15_ABCDE_02.jpg
│   └── ...
├── account2/
│   └── ...
└── ...
```

## Security Notes

- Keep your service account JSON file secure and private
- The service account only has access to folders you explicitly share
- Consider using a dedicated Google account for this automation
- Don't commit the JSON file to version control

## Troubleshooting

### "File not found" error
- Verify the folder ID is correct
- Ensure the service account has Editor permissions on the folder

### "Insufficient permissions" error
- Make sure Google Drive API is enabled
- Check service account permissions on the target folder

### Rate limiting
- Google Drive has upload quotas
- For large numbers of files, consider adding delays between uploads
