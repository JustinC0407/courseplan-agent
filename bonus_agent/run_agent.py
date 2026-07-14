"""CLI runner for the Summer 2026 CoursePlan agent."""

from agent import respond


def main() -> None:
    print("CoursePlan agent for Summer 2026. Type 'quit' or 'exit' to stop.")
    while True:
        user_message = input("User: ")
        if user_message.strip().lower() in {"quit", "exit"}:
            break
        print(f"Agent: {respond(user_message)}")


if __name__ == "__main__":
    main()
