from backend.ai_engine import generate_content

prompt = """
Explain Hybrid Renewable Energy Systems in simple language.

Include:
1. Introduction
2. Working principle
3. Advantages
4. Applications
5. Conclusion
"""

result = generate_content(prompt)

if result:
    print("\nGEMINI RESPONSE:\n")
    print(result)
else:
    print("Failed to generate content.")
