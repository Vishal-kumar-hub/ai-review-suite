from app.services.code_analyzer import analyze_code

code = 'password = "abc123"\nx = eval(input())\n'
result = analyze_code(code, "python")

print(result["scores"], result["security_risk"])
for issue in result["issues"]:
    print(issue["line"], issue["severity"], issue["title"])