# This code is written with the help of AI Cursor
import random

def generate_mathematics_question():
    """
    Generate a random mathematics question with at most 4 operators and 5 operands.
    All operands are between 1 and 100, operators are only + or -.
    Returns the short_question (the mathematical expression as a string).
    """
    # Randomly choose number of operands (2-5) and operators (1-4)
    num_operands = random.randint(2, 5)
    num_operators = num_operands - 1
    
    # Generate random operands (1-100)
    operands = [random.randint(1, 100) for _ in range(num_operands)]
    
    # Generate random operators (+ or -)
    operators = [random.choice(['+', '-']) for _ in range(num_operators)]
    
    # Build the expression string
    expression_parts = []
    for i in range(num_operands):
        expression_parts.append(str(operands[i]))
        if i < num_operators:
            expression_parts.append(operators[i])
    
    return ' '.join(expression_parts)

def generate_roman_numerals_question():
    """
    Generate a random roman numeral question.
    Generates a number between 1 and 3999, then converts it to roman numeral.
    Returns the roman numeral as a string.
    """
    number = random.randint(1, 3999)
    return int_to_roman(number)

def int_to_roman(num):
    """Convert integer to roman numeral"""
    values = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    symbols = ["M", "CM", "D", "CD", "C", "XC", "L", "XL", "X", "IX", "V", "IV", "I"]
    
    result = ""
    for i in range(len(values)):
        count = num // values[i]
        result += symbols[i] * count
        num -= values[i] * count
    
    return result

def generate_usable_addresses_question():
    """
    Generate a random subnet question asking for usable IP addresses.
    Returns the subnet in CIDR notation (e.g., "192.168.1.0/24").
    """
    # Generate random IP address (0-223 for first octet so 0 possible)
    ip_parts = [random.randint(0, 223) for _ in range(4)]
    
    # Generate random subnet mask (0-32 inclusive) to cover edge cases (/0..../32)
    subnet_bits = random.randint(0, 32)
    
    # Convert to CIDR notation
    ip_address = '.'.join(map(str, ip_parts))
    return f"{ip_address}/{subnet_bits}"

def generate_network_broadcast_question():
    """
    Generate a random subnet question asking for network and broadcast addresses.
    Returns the subnet in CIDR notation (e.g., "192.168.1.37/24").
    """
    # Generate random IP address (0-223 for first octet so 0 possible)
    ip_parts = [random.randint(0, 223) for _ in range(4)]
    
    # Generate random subnet mask (0-32 inclusive) to cover edge cases (/0..../32)
    subnet_bits = random.randint(0, 32)
    
    # Convert to CIDR notation
    ip_address = '.'.join(map(str, ip_parts))
    return f"{ip_address}/{subnet_bits}"

# Helper functions for answer generation (used by server)

def calculate_mathematics_answer(expression):
    """Calculate the answer to a mathematics expression"""
    # Simple evaluation for + and - only (left to right, no precedence)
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

def calculate_roman_numerals_answer(roman_numeral):
    """Calculate the decimal value of a roman numeral"""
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

def calculate_usable_ip_addresses_answer(subnet):
    """Calculate the number of usable IP addresses in a subnet"""
    ip, cidr = subnet.split('/')
    cidr = int(cidr)
    
    # Calculate total addresses in subnet
    total_addresses = 2 ** (32 - cidr)
    
    # Usable addresses = total - network - broadcast
    usable_addresses = total_addresses - 2
    
    return str(usable_addresses)

def calculate_network_broadcast_address_answer(subnet):
    """Calculate network and broadcast addresses of a subnet"""
    ip, cidr = subnet.split('/')
    cidr = int(cidr)
    
    # Convert IP to integer
    ip_parts = list(map(int, ip.split('.')))
    ip_int = (ip_parts[0] << 24) + (ip_parts[1] << 16) + (ip_parts[2] << 8) + ip_parts[3]
    
    # Calculate subnet mask
    subnet_mask = (0xFFFFFFFF << (32 - cidr)) & 0xFFFFFFFF
    
    # Calculate network address
    network_int = ip_int & subnet_mask
    
    # Calculate broadcast address
    broadcast_int = network_int | (0xFFFFFFFF >> cidr)
    
    # Convert back to IP addresses
    def int_to_ip(ip_int):
        return f"{(ip_int >> 24) & 0xFF}.{(ip_int >> 16) & 0xFF}.{(ip_int >> 8) & 0xFF}.{ip_int & 0xFF}"
    
    network_address = int_to_ip(network_int)
    broadcast_address = int_to_ip(broadcast_int)
    
    return f"{network_address} and {broadcast_address}"

