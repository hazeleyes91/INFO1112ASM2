# This code is written with the help of AI Cursor
import json
import signal
import socket
import sys
import time
import threading
from pathlib import Path
from typing import Any

from questions import (
    generate_mathematics_question,
    generate_roman_numerals_question,
    generate_usable_addresses_question,
    generate_network_broadcast_question
)

CONFIG = {}
connected_players = {} # {socket: {username, address, connected, score, answered, answer}}
player_scores = {}     # {username: total_score}
game_state = "waiting" # waiting, listening, finished
current_question = 0
current_question_data = None  # Store current question data

def encode_message(message: dict[str, Any]) -> bytes:
    """Encode JSON message to bytes with newline delimiter"""
    encoded = json.dumps(message).encode(encoding="utf-8")
    return encoded + b"\n"

def decode_message(data: bytes) -> dict[str, Any]:
    """Decode bytes to JSON message"""
    # Remove newline if present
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
    """Receive a JSON message from a client with newline handling"""
    try:
        if connection:
            buffer = b""
            while b"\n" not in buffer:
                chunk = connection.recv(1024)
                if not chunk:
                    return None
                buffer += chunk
            
            # Extract first complete message
            message, remaining = buffer.split(b"\n", 1)
            print(f"Received message: {decode_message(message)}")
            return decode_message(message)
    except Exception as e:
        print(f"Receive failed: {e}")
        return None

def add_player(connection: socket.socket, address: tuple[str, int]):
    """Add a new player to the game"""
    global connected_players, player_scores
    
    try:
        # Wait for HI message
        message = receive_message(connection)
        if message and message.get("message_type") == "HI":
            username = message.get("username", f"Player_{len(connected_players)}")
            
            # Add player to game
            connected_players[connection] = {
                "username": username,
                "address": address,
                "connected": True,
                "score": 0,
                "answered": False,
                "answer": None
            }
            player_scores[username] = 0
        
    except Exception as e:
        print(f"Player connection error: {e}")

def handle_client_connection(connection: socket.socket, address: tuple[str, int]):
    """Handle a client connection - runs in separate thread"""
    try:
        # Add player (waits for HI message)
        add_player(connection, address)
        
        # If player was successfully added, handle their messages
        if connection in connected_players:
            # Handle player messages during game
            while connection in connected_players:
                try:
                    message = receive_message(connection)
                    if message:
                        handle_player_message(connection, message)
                    else:
                        break
                except Exception as e:
                    print(f"Error receiving message from player: {e}")
                    break
        
    except Exception as e:
        print(f"Client connection error: {e}")
    finally:
        # Mark player as disconnected
        if connection in connected_players:
            connected_players[connection]["connected"] = False
            username = connected_players[connection]["username"]
            print(f"Player {username} disconnected (but stays in game)")

def remove_player(connection: socket.socket):
    """Remove a player from the game (for cleanup on server shutdown)"""
    global connected_players, player_scores
    if connection in connected_players:
        username = connected_players[connection]["username"]
        print(f"Removing player {username}")
        del connected_players[connection]

def handle_player_message(connection: socket.socket, message: dict[str, Any]):
    """Handle messages received from a player"""
    global game_state
    if not message or "message_type" not in message:
        return
    
    message_type = message.get("message_type")
    
    # Handle client messages
    if message_type == "ANSWER" and game_state == "listening":
        handle_player_answer(connection, message)
        
    elif message_type == "BYE":
        # Don't remove player, just mark as disconnected
        connected_players[connection]["connected"] = False
        
    elif message_type == "HI":
        pass

def handle_player_answer(connection: socket.socket, message: dict[str, Any]):
    """Handle a player's answer to a question"""
    global connected_players, player_scores, current_question, current_question_data
    
    if connection not in connected_players:
        return
    
    # Don't process answers from disconnected players
    if not connected_players[connection]["connected"]:
        return
    
    answer = message.get("answer", "")
    if not answer:
        return
    
    # Skip if player already answered this question
    if connected_players[connection]["answered"]:
        return
    
    # Get current question details
    question_type_name = CONFIG.get("question_types")[current_question]
    
    # Map question type names to function names
    question_type_map = {
        "Mathematics": "mathematics",
        "Roman Numerals": "roman_numerals", 
        "Usable IP Addresses of a Subnet": "usable_ip_addresses",
        "Network and Broadcast Address of a Subnet": "network_broadcast_address"
    }
    
    internal_type = question_type_map.get(question_type_name, question_type_name.lower())
    
    # Use stored question data
    if current_question_data:
        short_question = current_question_data.get("short_question")
    else:
        return
    
    # Calculate correct answer
    correct_answer = generate_question_answer(internal_type, short_question)
    
    # Check if answer is correct
    is_correct = (answer == correct_answer)
    
    # Mark player as answered
    connected_players[connection]["answered"] = True
    connected_players[connection]["answer"] = answer
    
    # Update score
    if is_correct:
        connected_players[connection]["score"] += 1
        feedback = CONFIG.get("correct_answer")
        # Substitute placeholders if they exist
        if '{answer}' in feedback or '{correct_answer}' in feedback:
            feedback = feedback.format(answer=answer, correct_answer=correct_answer)
    else:
        feedback = CONFIG.get("incorrect_answer")
        # Substitute placeholders if they exist
        if '{answer}' in feedback or '{correct_answer}' in feedback:
            feedback = feedback.format(answer=answer, correct_answer=correct_answer)
    
    # Send RESULT message back to player
    send_message(connection, {
        "message_type": "RESULT",
        "correct": is_correct,
        "feedback": feedback
    })

def send_to_all_players(message: dict[str, Any]):
    """Send message to all connected players"""
    for connection in list(connected_players.keys()):
        # Only send to connected players (skip disconnected ones)
        if connected_players[connection]["connected"]:
            try:
                send_message(connection, message)
            except Exception as e:
                print(f"Failed to send to player: {e}")
                # Mark as disconnected but don't remove (stays in game like Kahoot)
                if connection in connected_players:
                    connected_players[connection]["connected"] = False

def receive_answers():
    """Wait for players to send their answers"""
    # Wait for the players to send their answers
    timer = time.time() + CONFIG.get("question_seconds")
    all_answered = False
    
    while time.time() < timer and not all_answered:
        # Check if all connected players have answered
        all_answered = all(
            connected_players[conn]["answered"] 
            for conn in connected_players.keys()
            if connected_players[conn]["connected"]
        )
        
        if all_answered:
            break
        
        # Small sleep to avoid busy waiting
        time.sleep(0.1)
    
def generate_leaderboard_state() -> str:
    """Generate the leaderboard 'state' string with ranks and tie handling.

    Do not collapse duplicate usernames; list every player entry separately.
    """
    global connected_players, player_scores
    
    # Build list of (username, score) for every known player (connected or disconnected but still in game)
    entries = []
    for conn, info in connected_players.items():
        entries.append((info["username"], info["score"]))
    
    # Sort: score desc, username asc (lexicographic)
    sorted_items = sorted(entries, key=lambda item: (-item[1], item[0]))
    
    if not sorted_items:
        return "No players"
    
    lines = []
    prev_score = None
    current_rank = 0
    for index, (username, score) in enumerate(sorted_items):
        if prev_score is None or score < prev_score:
            # New rank is 1-based index position when score drops
            current_rank = index + 1
        # else: same rank as previous for a tie
        prev_score = score
        points_word = CONFIG.get("points_noun_singular" if score == 1 else "points_noun_plural")
        lines.append(f"{current_rank}. {username}: {score} {points_word}")
    
    return "\n".join(lines)

def generate_final_standings() -> str:
    """Generate the final standings string with heading and winner(s) line.

    Uses the same ordering and tie-numbering rules as the leaderboard state.
    Duplicate usernames are not collapsed.
    """
    # Build ranked lines using the same logic as leaderboard
    entries = []
    for conn, info in connected_players.items():
        entries.append((info["username"], info["score"]))

    if not entries:
        return CONFIG.get("final_standings_heading", "Final standings:")

    # Sort: score desc, username asc
    sorted_items = sorted(entries, key=lambda item: (-item[1], item[0]))

    lines = []
    prev_score = None
    current_rank = 0
    for index, (username, score) in enumerate(sorted_items):
        if prev_score is None or score < prev_score:
            current_rank = index + 1
        prev_score = score
        points_word = CONFIG.get("points_noun_singular" if score == 1 else "points_noun_plural")
        lines.append(f"{current_rank}. {username}: {score} {points_word}")

    # Determine winners (highest score), include duplicates, ordered lexicographically
    top_score = sorted_items[0][1]
    winners = sorted([name for name, score in sorted_items if score == top_score])

    if len(winners) == 1:
        winners_line = CONFIG.get("one_winner", "The winner is: {}").format(winners[0])
    else:
        winners_joined = ", ".join(winners)
        winners_line = CONFIG.get("multiple_winners", "The winners are: {}").format(winners_joined)

    heading = CONFIG.get("final_standings_heading", "Final standings:")
    return "\n".join([heading, *lines, winners_line])

def generate_question(question_type: str) -> dict[str, Any]:
    if question_type == "mathematics":
        short_question = generate_mathematics_question()
        return {
            "question_type": question_type,
            "short_question": short_question
        }
    elif question_type == "roman_numerals":
        short_question = generate_roman_numerals_question()
        return {
            "question_type": question_type,
            "short_question": short_question
        }
    elif question_type == "usable_ip_addresses":
        short_question = generate_usable_addresses_question()
        return {
            "question_type": question_type,
            "short_question": short_question
        }
    elif question_type == "network_broadcast_address":
        short_question = generate_network_broadcast_question()
        return {
            "question_type": question_type,
            "short_question": short_question
        }
    else:
        raise ValueError(f"Invalid question type: {question_type}")

def generate_question_answer(question_type: str, short_question: str) -> str:
    """Generate the correct answer for a question based on the question type and short question."""
    if question_type == "mathematics":
        return calculate_mathematics_answer(short_question)
    elif question_type == "roman_numerals":
        return calculate_roman_numerals_answer(short_question)
    elif question_type == "usable_ip_addresses":
        return calculate_usable_ip_addresses_answer(short_question)
    elif question_type == "network_broadcast_address":
        return calculate_network_broadcast_address_answer(short_question)
    else:
        raise ValueError(f"Invalid question type: {question_type}")

# Local copies of answer calculators to avoid importing these from questions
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

def start_game():
    # Send a READY message
    send_to_all_players({
        "message_type": "READY",
        "info": CONFIG.get("ready_info")
    })

def start_round():
    """Start a new question round"""
    global connected_players, current_question_data, game_state
    game_state = "listening"
    
    # Reset answered flags for all players
    for connection in connected_players:
        connected_players[connection]["answered"] = False
        connected_players[connection]["answer"] = None
    
    # Map question type names from config to internal function names
    question_type_map = {
        "Mathematics": "mathematics",
        "Roman Numerals": "roman_numerals",
        "Usable IP Addresses of a Subnet": "usable_ip_addresses",
        "Network and Broadcast Address of a Subnet": "network_broadcast_address"
    }
    
    question_type_name = CONFIG.get("question_types")[current_question]
    internal_question_type = question_type_map.get(question_type_name, question_type_name.lower())
    
    # Generate question
    question = generate_question(internal_question_type)
    current_question_data = question
    trivia_question = f"{CONFIG.get('question_word', 'Question')} {current_question + 1} ({question_type_name}):\n{CONFIG.get('question_formats').get(question_type_name).format(question.get('short_question'))}"
    # Send question to all players
    send_to_all_players({
        "message_type": "QUESTION", 
        "question_type": question_type_name,
        "short_question": question.get("short_question"),
        "time_limit": CONFIG.get("question_seconds"), 
        "trivia_question": trivia_question
    })

def end_round():
    """End the current round and send leaderboard"""
    global current_question, game_state
    game_state = "waiting"
    
    send_to_all_players({
        "message_type": "LEADERBOARD",
        "state": generate_leaderboard_state()
    })
    current_question += 1

def end_game():
    """End the game and send final standings"""
    global game_state, connected_players, connections
    game_state = "finished"
    
    final_standings = generate_final_standings()
    
    send_to_all_players({
        "message_type": "FINISHED",
        "final_standings": final_standings
    })
    # Give clients time to receive and print the final standings
    time.sleep(1)
    
    # Disconnect all clients
    for connection in list(connected_players.keys()):
        try:
            connection.close()
        except:
            pass
    connected_players.clear()

def load_config(config_path: str) -> dict:
    """Load and parse JSON configuration file with placeholder substitution"""
    try:
        with open(config_path, 'r') as file:
            config = json.load(file)
        
        # Substitute placeholders in string values
        config = substitute_placeholders(config)
        return config
    except json.JSONDecodeError as e:
        print(f"server.py: Invalid JSON in config file: {e}")
        sys.exit(1)
    except FileNotFoundError:
        print(f"server.py: File {config_path} does not exist")
        sys.exit(1)
    except Exception as e:
        print(f"server.py: Error reading config file: {e}")
        sys.exit(1)

def substitute_placeholders(config: dict) -> dict:
    """Replace placeholders in string values with actual config values"""
    # Runtime placeholders that should NOT be substituted at config load time
    RUNTIME_PLACEHOLDERS = {'answer', 'correct_answer'}
    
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
            # Check for any placeholders
            if '{' in obj:
                # Replace placeholders one by one
                import re
                def replace_placeholder(match):
                    key = match.group(1)
                    if key in RUNTIME_PLACEHOLDERS:
                        return match.group(0)  # Keep runtime placeholder unchanged
                    if key in flat_config:
                        return str(flat_config[key])
                    return match.group(0)
                return re.sub(r'\{([^}]+)\}', replace_placeholder, obj)
            return obj
        elif isinstance(obj, dict):
            return {k: substitute_strings(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [substitute_strings(item) for item in obj]
        else:
            return obj
    
    return substitute_strings(config)

def signal_handler(signum, frame):
    """Handle Ctrl+C gracefully"""
    # Close all connections
    for connection in list(connected_players.keys()):
        try:
            connection.close()
        except:
            pass
    sys.exit(0)

def main():
    # Your structure is as follows:
    # 0. Load and validate the config. Start hosting immediately (bind to port, listen for connections)
    # 1. Wait for the game to begin, that is, wait for 'players' (in the config) players to join
    # 2. Send a READY message to all players
    # 3. For each question type in the provided question types do the following:
    #    a. Generate the question
    #    b. Send the question to all connected players (not ones who have left)
    #    c. Wait question_seconds seconds OR for every player to answer the question
    #    d. Finish the round (behaviour is described in end_round)
    if len(sys.argv) != 3:
        print("server.py: Configuration not provided", file=sys.stderr)
        sys.exit(1)
    
    if sys.argv[1] != "--config":
        print("server.py: Configuration not provided", file=sys.stderr)
        sys.exit(1)
    
    config_path = Path(sys.argv[2])
    if not config_path.exists():
        print(f"server.py: File {sys.argv[2]} does not exist", file=sys.stderr)
        sys.exit(1)

    # Load configuration into global CONFIG
    global CONFIG
    CONFIG = load_config(config_path)

    # Set up signal handler for Ctrl+C
    signal.signal(signal.SIGINT, signal_handler)

    PORT = CONFIG.get('port')
    threads = []
    connections = []

    server_socket = None
    try:
        server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_socket.bind(('0.0.0.0', PORT))
        server_socket.listen(10)  # Allow up to 10 pending connections

        # Accept connections until we have enough players
        while len(connections) < CONFIG.get('players'):
            connection, address = server_socket.accept()
            connections.append(connection)
            thread = threading.Thread(target=handle_client_connection, args=(connection, address))
            thread.daemon = True  # Make threads daemon threads
            thread.start()
            threads.append(thread)
        
        # Wait until all players have sent HI messages and been added
        # Poll for a maximum of 10 seconds to avoid infinite waiting
        timeout = 10
        start_time = time.time()
        while len(connected_players) < CONFIG.get('players'):
            if time.time() - start_time > timeout:
                sys.exit(1)
            time.sleep(0.1)
        
        start_game()
        time.sleep(CONFIG.get('question_interval_seconds'))

        # Track current question number
        global current_question
        current_question = 0
        total_questions = len(CONFIG.get('question_types'))
        
        # Main game loop - iterate through each question
        while current_question < total_questions:
            start_round()
            receive_answers()
            
            # Check if this was the last question
            if current_question < total_questions - 1:
                end_round()
                # Wait before starting next round
                time.sleep(CONFIG.get('question_interval_seconds'))
            else:
                end_game()
                # Exit after FINISHED is sent
                break
                
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"server.py: Binding to port {PORT} was unsuccessful", file=sys.stderr)
    finally:
        # Clean up all connections
        for connection in connections:
            try:
                connection.close()
            except:
                pass
        
        # Wait for threads to finish
        for thread in threads:
            thread.join(timeout=0.5)
        
        # Close server socket
        if server_socket:
            try:
                server_socket.close()
            except:
                pass

if __name__ == "__main__":
    main()