# server.py
import socket
import threading
import time
import random

# Configuration constants
TCP_HOST = ''            # Listen on all interfaces
TCP_PORT = 50000         # TCP port for setup phase
UDP_PORT = 50001         # UDP port for guessing phase
MIN_PLAYERS = 2
MAX_PLAYERS = 4

# Timing constants
GAME_DURATION = 60       # total seconds for guessing phase
GUESS_TIMEOUT = 10       # seconds per UDP receive timeout
ADDITIONAL_WAIT = 10     # seconds to wait for extra players after minimum reached

# Global state
clients = []             # list of (conn, addr, name)
clients_lock = threading.Lock()


def broadcast_start():
    """
    Notify all clients that the game is starting: list players and instructions.
    """
    players = [n for (_, _, n) in clients]
    waiting = "Waiting Room:\n" + "\n".join(players) + "\n\n"
    info = f"Game started with players: {', '.join(players)}\n"
    info += f"You have {GAME_DURATION} seconds to guess the number (1-100)!\n\n"
    instr = (
        f"Number range: 1-100\n"
        f"Send guesses via UDP port {UDP_PORT}\n"
        f"Time limit: {GAME_DURATION}s total, {GUESS_TIMEOUT}s per guess\n"
    )
    msg = waiting + info + instr
    with clients_lock:
        for conn, _, _ in clients:
            try:
                conn.sendall(msg.encode())
            except:
                pass


def broadcast_disconnection(name):
    """
    Inform remaining clients that 'name' has disconnected mid-game.
    """
    msg = f"DISCONNECT:{name}"
    with clients_lock:
        for conn, _, _ in clients:
            try:
                conn.sendall(msg.encode())
            except:
                pass


def monitor_client(conn):
    """
    Thread target: watch a client's TCP socket.
    On clean close or error, remove them and broadcast_disconnection.
    """
    conn.settimeout(1.0)
    with clients_lock:
        name = next((n for (c, _, n) in clients if c is conn), None)
    try:
        while True:
            try:
                data = conn.recv(1)
            except socket.timeout:
                continue
            if not data:
                raise ConnectionError
    except ConnectionError:
        print(f"[SERVER][monitor] detected disconnect of {name}")
    except Exception as e:
        print(f"[SERVER][monitor] error on {name}: {e}")
    finally:
        with clients_lock:
            clients[:] = [(c, a, n) for (c, a, n) in clients if c is not conn]
        print(f"[SERVER] Player {name} has disconnected!")
        broadcast_disconnection(name)
        try:
            conn.close()
        except:
            pass


def tcp_setup_phase():
    tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp_sock.bind((TCP_HOST, TCP_PORT))
    tcp_sock.listen(MAX_PLAYERS)
    print(f"[TCP] Listening for players on port {TCP_PORT}...")

    while len(clients) < MIN_PLAYERS:
        conn, addr = tcp_sock.accept()
        try:
            if conn.recv(1024).decode().strip() != 'JOIN':
                conn.close()
                continue
            conn.sendall(b'SEND_NAME')
            name = conn.recv(1024).decode().strip()
            with clients_lock:
                if name in [n for (_, _, n) in clients]:
                    conn.sendall(b'Use another player name')
                    conn.close()
                else:
                    clients.append((conn, addr, name))
                    threading.Thread(target=monitor_client, args=(conn,), daemon=True).start()
                    print(f"Player joined: {name} from {addr}")
        except Exception as e:
            print(f"Error registering client {addr}: {e}")
            conn.close()

    print(f"Minimum players reached ({MIN_PLAYERS}). Waiting {ADDITIONAL_WAIT}s for extras...")
    tcp_sock.settimeout(ADDITIONAL_WAIT)
    start = time.time()
    while time.time() - start < ADDITIONAL_WAIT and len(clients) < MAX_PLAYERS:
        try:
            conn, addr = tcp_sock.accept()
        except socket.timeout:
            break
        try:
            if conn.recv(1024).decode().strip() != 'JOIN':
                conn.close()
                continue
            conn.sendall(b'SEND_NAME')
            name = conn.recv(1024).decode().strip()
            with clients_lock:
                if name in [n for (_, _, n) in clients]:
                    conn.sendall(b'Use another player name')
                    conn.close()
                else:
                    clients.append((conn, addr, name))
                    threading.Thread(target=monitor_client, args=(conn,), daemon=True).start()
                    print(f"Additional player joined: {name} from {addr}")
        except Exception as e:
            print(f"Error registering extra client {addr}: {e}")
            conn.close()

    print(f"Starting game with {len(clients)} player(s).")
    broadcast_start()
    return tcp_sock


def udp_guessing_phase():
    secret = random.randint(1, 100)
    print(f"[UDP] Secret number is {secret}")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((TCP_HOST, UDP_PORT))
    sock.settimeout(GUESS_TIMEOUT)
    start = time.time()
    winner = None
    while time.time() - start < GAME_DURATION and not winner:
        try:
            data, addr = sock.recvfrom(1024)
        except socket.timeout:
            continue
        msg = data.decode().strip()
        if ':' not in msg:
            continue
        name, guess_str = msg.split(':', 1)
        try:
            guess = int(guess_str)
        except:
            continue
        if guess < 1 or guess > 100:
            sock.sendto(b'OUT_OF_RANGE', addr)
            continue
        if guess < secret:
            sock.sendto(b'HIGHER', addr)
        elif guess > secret:
            sock.sendto(b'LOWER', addr)
        else:
            sock.sendto(b'CORRECT', addr)
            winner = name
    sock.close()
    return winner, secret


def announce_result(winner, secret):
    """
    Send final RESULT to all clients and clean up disconnected ones.
    Also log game completion and winner.
    """
    alive = []
    with clients_lock:
        for conn, addr, name in clients:
            try:
                msg = f"RESULT:{secret}:{winner or 'TIME_UP'}"
                conn.sendall(msg.encode())
                alive.append((conn, addr, name))
            except:
                print(f"[SERVER] Client {addr} ({name}) disconnected before result")
                try:
                    conn.close()
                except:
                    pass
        clients[:] = alive
    print(f"[SERVER] Announcement sent to {len(clients)} player(s).")
    # Now announce completion on server console
    if winner:
        print(f"Game completed. Winner: {winner}")
    else:
        print("Game completed. No winner.")


def main():
    round_no = 1
    while True:
        with clients_lock:
            clients.clear()
        print(f"----- Starting Round {round_no} -----")
        tcp_sock = tcp_setup_phase()
        winner, secret = udp_guessing_phase()
        announce_result(winner, secret)
        tcp_sock.close()
        if input("Start a new round? (y/n): ").strip().lower() != 'y':
            print("Shutting down server. Goodbye!")
            break
        round_no += 1


if __name__ == '__main__':
    main()
