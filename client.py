# This code is written with the help of AI Cursor
import json
import requests
import sys
import socket
import threading
from pathlib import Path
from typing import Any, Literal
import time

CONFIG = {}
connection = None
current_question_pending = False
CLIENT_MODE = "you"
# Buffer to accumulate partial incoming data from the server
_RECV_BUFFER: bytes = b""

def encode_message(message: dict[str, Any]) -> bytes:
    """Encode JSON message to bytes with newline delimiter"""
    encoded = json.dumps(message).encode(encoding="utf-8")
    return encoded + b"\n"

def decode_message(data: bytes) -> dict[str, Any]:
    """Decode bytes to JSON message"""
    data = data.rstrip(b"\n")
    return json.loads(data.decode(encoding="utf-8"))

def send_message(connection: socket.socket, data: dict[str, Any]):
    """Send a JSON message to a client with proper encoding and newline"""
    try:
        if connection:
            encoded = encode_message(data)
            connection.sendall(encoded)
    except Exception as e:
        print(f"Send failed: {e}")

def receive_message(connection: socket.socket) -> dict[str, Any]:
    """Receive one JSON message (newline-delimited), preserving leftovers for next call."""
    global _RECV_BUFFER
    try:
        if not connection:
            return None

        # If we already have a full frame buffered, return it first
        if b"\n" in _RECV_BUFFER:
            frame, _RECV_BUFFER = _RECV_BUFFER.split(b"\n", 1)
            return decode_message(frame)

        # Read until we get at least one complete frame
        while b"\n" not in _RECV_BUFFER:
            chunk = connection.recv(1024)
            if not chunk:
                return None
            _RECV_BUFFER += chunk

        frame, _RECV_BUFFER = _RECV_BUFFER.split(b"\n", 1)
        return decode_message(frame)
    except Exception as e:
        print(f"Receive failed: {e}")
        return None

def connect(port: int, host: str, username: str) -> socket.socket:
    try: 
        client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_socket.connect((host, port))
        
        # Send HI message
        hi_msg = {"message_type": "HI", "username": username}
        send_message(client_socket, hi_msg)
        return client_socket
    except Exception as e:
        print(f"Connection failed")
        return None

def disconnect():
    global connection
    try:
        if connection:
            bye_msg = {"message_type": "BYE"}
            send_message(connection, bye_msg)
            connection.close()
            connection = None
    except Exception as e:
        print(f"Disconnection failed: {e}")
        connection = None

def answer_question_ollama(question: str, request_timeout_seconds: float | None = 5) -> str:
    """Call the local mock Ollama server and return the assistant message content."""
    global CONFIG
    try:
        url = f"http://{CONFIG.get('ollama_config')['ollama_host']}:{CONFIG.get('ollama_config')['ollama_port']}/api/chat"
        payload = {
            "model": CONFIG.get('ollama_config')['ollama_model'],
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Answer this question with just the answer, no explanation.\n"
                        "For usable IP addresses, reply with just the number.\n"
                        "For network and broadcast, reply as: <network> and <broadcast>.\n"
                        f"Question: {question}"
                    ),
                }
            ],
            "stream": False,
        }
        raw_timeout = 5.0 if request_timeout_seconds is None else float(request_timeout_seconds)
        http_timeout = max(0.1, min(raw_timeout, 10.0))
        resp = requests.post(url, json=payload, timeout=http_timeout)
        resp.raise_for_status()
        data = resp.json()
        message = data.get("message", {})
        return str(message.get("content", ""))
    except Exception:
        return ""

def run_with_timeout(func, args=(), kwargs=None, timeout_seconds: float | None = None):
    """Run a callable in a background thread and return its result if it finishes before timeout; otherwise return None."""
    if kwargs is None:
        kwargs = {}
    result_container = {"value": None}
    def target():
        result_container["value"] = func(*args, **kwargs)
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout_seconds)
    if thread.is_alive():
        return None
    return result_container["value"]

# === Auto-mode local answer calculators (copied from server/question.py logic) ===
def calculate_mathematics_answer(expression: str) -> str:
    parts = expression.split()
    result = int(parts[0])
    for i in range(1, len(parts), 2):
        operator = parts[i]
        operand = int(parts[i + 1])
        if operator == '+':
            result += operand
        elif operator == '-':
            result -= operand
    return str(result)

def calculate_roman_numerals_answer(roman_numeral: str) -> str:
    roman_values = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}
    total = 0
    prev_value = 0
    for char in reversed(roman_numeral):
        value = roman_values[char]
        if value < prev_value:
            total -= value
        else:
            total += value
        prev_value = value
    return str(total)

def calculate_usable_ip_addresses_answer(subnet: str) -> str:
    ip, cidr = subnet.split('/')
    cidr = int(cidr)
    total_addresses = 2 ** (32 - cidr)
    usable_addresses = total_addresses - 2
    return str(usable_addresses)

def calculate_network_broadcast_address_answer(subnet: str) -> str:
    ip, cidr = subnet.split('/')
    cidr = int(cidr)
    ip_parts = list(map(int, ip.split('.')))
    ip_int = (ip_parts[0] << 24) + (ip_parts[1] << 16) + (ip_parts[2] << 8) + ip_parts[3]
    subnet_mask = (0xFFFFFFFF << (32 - cidr)) & 0xFFFFFFFF
    network_int = ip_int & subnet_mask
    broadcast_int = network_int | (0xFFFFFFFF >> cidr)
    def int_to_ip(ip_int: int) -> str:
        return f"{(ip_int >> 24) & 0xFF}.{(ip_int >> 16) & 0xFF}.{(ip_int >> 8) & 0xFF}.{ip_int & 0xFF}"
    network_address = int_to_ip(network_int)
    broadcast_address = int_to_ip(broadcast_int)
    return f"{network_address} and {broadcast_address}"

def auto_compute_answer(question_type: str, short_question: str) -> str:
    """Compute the auto answer based on the server-provided question_type and short_question."""
    if question_type == "Mathematics":
        return calculate_mathematics_answer(short_question)
    if question_type == "Roman Numerals":
        return calculate_roman_numerals_answer(short_question)
    if question_type == "Usable IP Addresses of a Subnet":
        return calculate_usable_ip_addresses_answer(short_question)
    if question_type == "Network and Broadcast Address of a Subnet":
        return calculate_network_broadcast_address_answer(short_question)
    return ""

def handle_command(command: str):
    """Handle commands from the user"""
    if command.strip().startswith("CONNECT"):
        # CONNECT <host>:<port>
        host = command.split()[1].split(":")[0]
        port = int(command.split()[1].split(":")[1])
        global connection
        connection = connect(port,host,CONFIG.get("username"))
    elif command.strip().startswith("DISCONNECT"):
        # DISCONNECT
        if connection:
            disconnect()
        else:
            print("Not connected to a server")
    elif command.strip().startswith("EXIT"):
        # EXIT
        if connection:
            disconnect()
        exit()
    else:
        # If a question is pending, treat any non-command input as an ANSWER
        global current_question_pending
        if current_question_pending and command:
            if not connection:
                print("Not connected to a server")
                return
            send_message(connection, {"message_type": "ANSWER", "answer": command})
        else:
            print("Unknown command. Use: CONNECT <host>:<port>, DISCONNECT, EXIT")


def handle_received_message(message: dict[str, Any]):
    """Handle received messages from server based on message_type"""
    global current_question_pending
    if not message or "message_type" not in message:
        print("Received invalid message")
        return
    
    message_type = message.get("message_type")
    
    if message_type == "READY":
        # READY: Game is starting
        ready_message = message.get("info", "Broke")
        print(ready_message)
        
    elif message_type == "QUESTION":
        # QUESTION: A question has been sent
        question_type = message.get("question_type", "")
        question = message.get("trivia_question", "")
        short_question = message.get("short_question", "")
        
        current_question_pending = True
        print(question)
        if CLIENT_MODE == "auto":
            ans = auto_compute_answer(question_type, short_question)
            if ans:
                send_message(connection, {"message_type": "ANSWER", "answer": ans})
            else:
                print("Could not compute answer automatically.")
        elif CLIENT_MODE == "ai":
            # Call Ollama synchronously using the server-provided time limit (default 5s)
            try:
                tl = float(message.get("time_limit"))
            except Exception:
                tl = 5.0
            ans = answer_question_ollama(question, request_timeout_seconds=tl)
            if ans:
                send_message(connection, {"message_type": "ANSWER", "answer": ans})
        
    elif message_type == "RESULT":
        # RESULT: Feedback on answer
        feedback = message.get("feedback", "")
        correct = message.get("correct", False)
        
        print(feedback)
        # Prevent further answers for this question
        current_question_pending = False
        
    elif message_type == "LEADERBOARD":
        # LEADERBOARD: Current standings
        leaderboard = message.get("state", "")
        
        print(leaderboard)
        current_question_pending = False
        
    elif message_type == "FINISHED":
        # FINISHED: Game is complete
        standings = message.get("final_standings", "")
        
        print(standings)
        current_question_pending = False
        
    else:
        print(f"Unknown message type: {message_type}")

def message_listener():
    """Continuously listen for messages from the server"""
    global connection
    while connection:
        try:
            message = receive_message(connection)
            if message:
                handle_received_message(message)
            else:
                connection = None
                break
        except Exception as e:
            print(f"Error receiving message: {e}")
            connection = None
            break

def load_config(config_path: str) -> dict:
    """Load and parse JSON configuration file with placeholder substitution"""
    try:
        with open(config_path, 'r') as file:
            config = json.load(file)
        
        # Substitute placeholders in string values
        config = substitute_placeholders(config)
        return config
    except json.JSONDecodeError as e:
        print(f"client.py: Invalid JSON in config file: {e}")
        sys.exit(1)
    except FileNotFoundError:
        print(f"client.py: File {config_path} does not exist")
        sys.exit(1)
    except Exception as e:
        print(f"client.py: Error reading config file: {e}")
        sys.exit(1)

def substitute_placeholders(config: dict) -> dict:
    """Replace placeholders in string values with actual config values"""
    # Flatten config for easy lookup
    flat_config = {}
    def flatten_dict(d, prefix=''):
        for key, value in d.items():
            if isinstance(value, dict):
                flatten_dict(value, f"{prefix}{key}_")
            else:
                flat_config[f"{prefix}{key}"] = value
    
    flatten_dict(config)
    
    # Substitute placeholders in all string values
    def substitute_strings(obj):
        if isinstance(obj, str):
            try:
                # Check if string has positional placeholders {}
                if '{}' in obj:
                    # Handle mixed placeholders: substitute named ones, keep positional ones
                    import re
                    # Replace named placeholders {key} with their values
                    def replace_named(match):
                        key = match.group(1)
                        if key in flat_config:
                            return str(flat_config[key])
                        else:
                            print(f"Warning: Named placeholder '{key}' not found in config")
                            return match.group(0)  # Return original {key}
                    
                    # Find all named placeholders {key} and replace them
                    result = re.sub(r'\{([^}]+)\}', replace_named, obj)
                    return result
                else:
                    # For named placeholders only, substitute with config values
                    return obj.format(**flat_config)
            except (KeyError, ValueError) as e:
                print(f"Warning: Placeholder error in '{obj}': {e}")
                return obj
        elif isinstance(obj, dict):
            return {k: substitute_strings(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [substitute_strings(item) for item in obj]
        else:
            return obj
    
    return substitute_strings(config)

def main():

    if len(sys.argv) != 3:
        print("client.py: Configuration not provided", file=sys.stderr)
        sys.exit(1)
    
    if sys.argv[1] != "--config":
        print("client.py: Configuration not provided", file=sys.stderr)
        sys.exit(1)
    
    config_path = Path(sys.argv[2])
    if not config_path.exists():
        print(f"client.py: File {sys.argv[2]} does not exist", file=sys.stderr)
        sys.exit(1)


    
    global CONFIG, connection, CLIENT_MODE
    CONFIG = load_config(config_path)

    # Validate ollama_config if client_mode is "ai"
    if CONFIG.get("client_mode") == "ai":
        if not CONFIG.get("ollama_config"):
            print("client.py: Missing values for Ollama configuration", file=sys.stderr)
            sys.exit(1)
    
    CLIENT_MODE = str(CONFIG.get('client_mode', 'you'))
    # Start listening for messages in a separate thread
    listener_thread = None
    
    try:
        while True:
            try:
                command = input()
            except EOFError:
                # Keep the client alive to receive server messages if connected
                if connection:
                    time.sleep(0.1)
                    continue
                # If not connected, exit gracefully
                break

            if command.strip().startswith("CONNECT"):
                # Start message listener thread when connecting
                if connection:
                    print("Already connected to a server", file=sys.stderr)
                else:
                    handle_command(command)
                    if connection:
                        listener_thread = threading.Thread(target=message_listener, daemon=True)
                        listener_thread.start()
            else:
                handle_command(command)
                
    except KeyboardInterrupt:
        print("\nExiting...")
        if connection:
            disconnect()
    finally:
        if listener_thread:
            # Give time for listener to finish
            pass


if __name__ == "__main__":
    main()