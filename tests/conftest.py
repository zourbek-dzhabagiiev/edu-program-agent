import os

# Подставная модель отвечает по порядку вызовов: модули идут по очереди, критерии аттестации отдельным тестам.
os.environ.setdefault("ASSESSMENT_WORKERS", "1")
os.environ.setdefault("ASSESSMENT_ATTESTATION", "0")
