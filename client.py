# client.py
import socket
import time
import sys

TCP_HOST = 'localhost'
TCP_PORT = 50000
UDP_PORT = 50001
GAME_DURATION = 60
GUESS_TIMEOUT = 10


def tcp_setup():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((TCP_HOST, TCP_PORT))
    sock.sendall(b'JOIN')
    resp = sock.recv(1024).decode().strip()
    if resp == 'SEND_NAME':
        name = input('Enter your player name: ').strip()
        sock.sendall(name.encode())
        return sock, name
    print('Could not join:', resp)
    sock.close()
    return None, None


def udp_guessing(name, tcp_sock):
    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_sock.settimeout(GUESS_TIMEOUT)
    tcp_sock.settimeout(0.1)  # non-blocking check for server messages
    start = time.time()
    print('UDP connection established')

    while time.time() - start < GAME_DURATION:
        # check for disconnect message
        try:
            msg = tcp_sock.recv(1024).decode().strip()
            if msg.startswith('DISCONNECT:'):
                disc = msg.split(':', 1)[1]
                ans = input(f"\n**{disc} has disconnected. Continue playing? (yes/no)** ").strip().lower()
                if not ans.startswith('y'):
                    print('You chose to leave the game. Goodbye!')
                    return False
                print('Continuing with remaining players...\n')
        except socket.timeout:
            pass
        except:
            return False

        guess = input('Enter your guess (1-100) or q to quit: ').strip().lower()
        if guess == 'q':
            print('You have quit the game.')
            udp_sock.close()
            sys.exit(0)
        if not guess.isdigit():
            continue

        udp_sock.sendto(f"{name}:{guess}".encode(), (TCP_HOST, UDP_PORT))
        try:
            feedback, _ = udp_sock.recvfrom(1024)
            fb = feedback.decode()
            print('Feedback:', fb)
            if fb == 'CORRECT':
                break
        except socket.timeout:
            print('Feedback: Time is up! No one won.')
            break
        except ConnectionResetError:
            print('Server closed the round.')
            break

    udp_sock.close()
    return True


def await_result(tcp_sock):
    try:
        data = tcp_sock.recv(1024).decode().strip()
        if data.startswith('RESULT:'):
            _, secret, winner = data.split(':', 2)
            print('\n=== GAME RESULTS ===')
            print(f'Target number was: {secret}')
            if winner == 'TIME_UP':
                print('No one won the game.')
            else:
                print(f'Winner: {winner}')
        else:
            print('Unexpected server message:', data)
    except:
        pass
    finally:
        tcp_sock.close()


def main():
    tcp_sock, player_name = tcp_setup()
    if not tcp_sock:
        return
    print(f'Connected as {player_name}')

    banner = tcp_sock.recv(1024).decode()
    print(banner)

    continued = udp_guessing(player_name, tcp_sock)
    if continued:
        await_result(tcp_sock)

if __name__ == '__main__':
    main()
