
$folders = @(
"frontend/dashboards",
"frontend/pages/organizations",
"frontend/pages/elections",
"frontend/pages/candidates",
"frontend/pages/voters",
"frontend/pages/verification",
"frontend/pages/voting",
"frontend/pages/receipts",
"frontend/pages/results",
"frontend/css",
"frontend/js",
"frontend/assets/images",
"frontend/assets/icons",
"backend/app/services",
"backend/app/utils",
"backend/tests",
"database",
"docs"
)

$files = @(
"frontend/index.html",
"frontend/login.html",
"frontend/register.html",
"frontend/dashboards/super-admin.html",
"frontend/dashboards/organization-admin.html",
"frontend/dashboards/voter.html",
"frontend/dashboards/candidate.html",
"frontend/dashboards/auditor.html",
"frontend/css/style.css",
"frontend/js/main.js",
"backend/app/__init__.py",
"backend/app/routes.py",
"backend/app/models.py",
"backend/app/extensions.py",
"backend/app/services/auth_service.py",
"backend/app/services/election_service.py",
"backend/app/services/voter_service.py",
"backend/app/services/candidate_service.py",
"backend/app/services/verification_service.py",
"backend/app/services/voting_service.py",
"backend/app/services/ledger_service.py",
"backend/app/services/ai_service.py",
"backend/app/services/receipt_service.py",
"backend/app/services/result_service.py",
"backend/app/utils/security.py",
"backend/app/utils/helpers.py",
"backend/config.py",
"backend/requirements.txt",
"backend/run.py",
"backend/tests/__init__.py",
"database/schema.sql",
"database/seed_data.sql",
"docs/architecture.md",
"docs/database.md",
"docs/user-guide.md",
".env.example",
".gitignore",
"README.md"
)

foreach ($folder in $folders) {
    New-Item -ItemType Directory -Path $folder -Force | Out-Null
}

foreach ($file in $files) {
    if (-not (Test-Path $file)) {
        New-Item -ItemType File -Path $file | Out-Null
    }
}

Write-Host "OX-SMARTVOTE structure created successfully!" -ForegroundColor Green
