import html
import json
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent / "backend"
if backend_dir.is_dir():
    sys.path.insert(0, str(backend_dir))

from app.main import app  # noqa: E402

openapi_json = json.dumps(app.openapi()).replace("<", "\\u003c")

doc_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>{html.escape(app.title)} - Swagger UI</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    SwaggerUIBundle({{
      spec: {openapi_json},
      dom_id: '#swagger-ui',
      presets: [SwaggerUIBundle.presets.apis],
    }});
  </script>
</body>
</html>
"""

output_path = Path("swagger_docs.html")
output_path.write_text(doc_html, encoding="utf-8")

print(f"Ready! Open {output_path.resolve()} in your browser to view the Swagger UI.")