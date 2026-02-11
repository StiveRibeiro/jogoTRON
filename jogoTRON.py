# -*- coding: utf-8 -*-
import pygame
import paho.mqtt.client as mqtt
import json
import sys
import random
import time

# --- Constantes e Configurações ---
WIN_SCORE = 3
MAX_PLAYERS = 4
COUNTDOWN_SECONDS = 10

# --- Layout da Tela ---
SCREEN_WIDTH, SCREEN_HEIGHT = 800, 680
TOP_PANEL_HEIGHT = 80
GRID_SIZE = 10
MARGIN = 10 # Margem para as laterais e parte inferior

# 1. Calcula o espaço disponível para a área de jogo
available_width = SCREEN_WIDTH - (2 * MARGIN)
available_height = SCREEN_HEIGHT - TOP_PANEL_HEIGHT - MARGIN

# 2. Calcula o número máximo de células e garante que seja ímpar
max_grid_w = available_width // GRID_SIZE
max_grid_h = available_height // GRID_SIZE
GRID_WIDTH = max_grid_w if max_grid_w % 2 != 0 else max_grid_w - 1
GRID_HEIGHT = max_grid_h if max_grid_h % 2 != 0 else max_grid_h - 1

# 3. Calcula o tamanho real da área de jogo com base na grade final
game_area_width = GRID_WIDTH * GRID_SIZE
game_area_height = GRID_HEIGHT * GRID_SIZE

# 4. Cria o retângulo da área de jogo, perfeitamente centralizado
game_area_x = (SCREEN_WIDTH - game_area_width) // 2
game_area_y = TOP_PANEL_HEIGHT + (available_height - game_area_height) // 2
GAME_AREA_RECT = pygame.Rect(game_area_x, game_area_y, game_area_width, game_area_height)


# Cores
COLOR_BLACK = (0, 0, 0)
COLOR_WHITE = (255, 255, 255)
COLOR_PANEL_BG = (10, 10, 25)

PLAYER_CONFIG = {
    "1": {"name": "Jogador 1", "color_hex": "ff0000"},
    "2": {"name": "Jogador 2", "color_hex": "00ccff"},
    "3": {"name": "Jogador 3", "color_hex": "ffff00"},
    "4": {"name": "Jogador 4", "color_hex": "00ff00"}
}

# --- Configuração MQTT ---
BROKER_ADDRESS = "192.168.23.83"
PORT = 1883
TOPIC_BASE = ""
TOPIC_CONNECTIONS = ""
TOPIC_PLAYER_CONNECTION = ""
TOPIC_MOVEMENTS = ""
TOPIC_CONTROL = ""

# --- Estado do Jogo (Variáveis Globais) ---
game_state = {
    "players": {}, "game_over": True, "match_over": False, "winner": None,
    "lobby_phase": True, "countdown_start": 0
}
# Variáveis de modo
is_spectator = False
PLAYER_ID = ""
PLAYER_NUM = ""
PLAYER_NAME = ""

# --- Funções Auxiliares ---
def hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

START_POSITIONS = [
    {"pos": [GRID_WIDTH // 4, GRID_HEIGHT // 2], "direction": "right"},
    {"pos": [GRID_WIDTH * 3 // 4, GRID_HEIGHT // 2], "direction": "left"},
    {"pos": [GRID_WIDTH // 2, GRID_HEIGHT // 4], "direction": "down"},
    {"pos": [GRID_WIDTH // 2, GRID_HEIGHT * 3 // 4], "direction": "up"}
]

def reset_player_for_new_round(player_data):
    player_keys = sorted(game_state["players"].keys())
    player_index = player_keys.index(player_data["id"])
    start_info = START_POSITIONS[player_index % len(START_POSITIONS)]
    player_data.update({'pos': list(start_info['pos']),'direction': start_info['direction'],'trail': [],'alive': True})
    return player_data

def create_new_player(player_id, player_name, color_hex):
    player_keys = sorted(list(game_state["players"].keys()) + [player_id])
    player_index = player_keys.index(player_id)
    start_info = START_POSITIONS[player_index % len(START_POSITIONS)]
    player_data = {
        "id": player_id, "name": player_name, "color": hex_to_rgb(color_hex),
        "color_hex": color_hex, "score": 0, 'pos': list(start_info['pos']),
        'direction': start_info['direction'], 'trail': [], 'alive': True
    }
    return player_data

# --- Funções de Rede (Callbacks MQTT) ---
def on_connect(client, userdata, flags, rc):
    # Função unificada para jogadores e espectadores
    if rc == 0:
        mode = "ESPECTADOR" if is_spectator else "JOGADOR"
        print(f"Conectado ao Broker MQTT como {mode}!")
        print(f"Escutando no tópico base: {TOPIC_BASE}")
        # Se inscreve em todos os subtópicos da sala
        client.subscribe(f"{TOPIC_BASE}/#", 0)
    else:
        print(f"Falha ao conectar, código: {rc}")

def on_message(client, userdata, msg):
    global game_state
    
    if not msg.payload:
        player_id_to_remove = msg.topic.split('/')[-1]
        if player_id_to_remove in game_state["players"]:
            print(f"Jogador {game_state['players'][player_id_to_remove]['name']} desconectado.")
            del game_state["players"][player_id_to_remove]
        return

    try:
        payload = json.loads(msg.payload.decode())
        
        if msg.topic.startswith(TOPIC_CONNECTIONS):
            player_id = payload.get("player_id")
            if payload.get("type") == "join" and player_id not in game_state["players"]:
                print(f"Jogador {payload.get('name')} entrou na sala.")
                game_state["players"][player_id] = create_new_player(
                    player_id, payload["name"], payload["color_hex"]
                )
                if len(game_state["players"]) >= 2 and game_state["lobby_phase"]:
                    game_state["countdown_start"] = time.time()
        
        elif msg.topic == TOPIC_MOVEMENTS:
            player_id = payload.get("player_id")
            if player_id in game_state["players"]:
                game_state["players"][player_id]["direction"] = payload["direction"]
        
        elif msg.topic == TOPIC_CONTROL:
            if payload.get("action") == "start_round":
                last_winner = payload.get("winner")
                if last_winner and last_winner in game_state["players"]:
                    game_state["players"][last_winner]["score"] += 1
                
                final_winner_id = next((pid for pid, pdata in game_state["players"].items() if pdata["score"] >= WIN_SCORE), None)
                if final_winner_id:
                    game_state.update({"match_over": True, "game_over": True, "winner": game_state["players"][final_winner_id]["name"]})
                else:
                    for p_id in game_state["players"]:
                        reset_player_for_new_round(game_state["players"][p_id])
                    game_state.update({"game_over": False, "lobby_phase": False, "winner": None})
    except (json.JSONDecodeError, KeyError) as e:
        print(f"Erro ao processar mensagem: {e}, Payload: {msg.payload}")

# --- Função de Desenho ---
def draw_elements(surface, font_score, font_info):
    surface.fill(COLOR_BLACK)
    pygame.draw.rect(surface, COLOR_PANEL_BG, (0, 0, SCREEN_WIDTH, TOP_PANEL_HEIGHT))
    pygame.draw.line(surface, COLOR_WHITE, (0, TOP_PANEL_HEIGHT - 1), (SCREEN_WIDTH, TOP_PANEL_HEIGHT - 1), 2)

    # --- MUDANÇA: Desenha a "caixa" da área de jogo ---
    pygame.draw.rect(surface, COLOR_WHITE, GAME_AREA_RECT, 1)

    for p_data in game_state["players"].values():
        # --- MUDANÇA: Ajusta as coordenadas de desenho para a área de jogo centralizada ---
        draw_x = p_data["pos"][0] * GRID_SIZE + GAME_AREA_RECT.left
        draw_y = p_data["pos"][1] * GRID_SIZE + GAME_AREA_RECT.top

        if p_data["alive"]:
            pygame.draw.rect(surface, p_data["color"], (draw_x, draw_y, GRID_SIZE, GRID_SIZE))
        
        for seg in p_data["trail"]:
            draw_seg_x = seg[0] * GRID_SIZE + GAME_AREA_RECT.left
            draw_seg_y = seg[1] * GRID_SIZE + GAME_AREA_RECT.top
            pygame.draw.rect(surface, p_data["color"], (draw_seg_x, draw_seg_y, GRID_SIZE, GRID_SIZE), 1)
    
    y_offset = 10
    for p_data in sorted(game_state["players"].values(), key=lambda x: x["name"]):
        surf = font_score.render(f"{p_data['name']}: {p_data['score']}", True, p_data["color"])
        surface.blit(surf, (10, y_offset)); y_offset += 25
    
    if game_state["game_over"]:
        msg = ""
        if game_state["lobby_phase"]:
            if len(game_state["players"]) < 2:
                msg = "Aguardando o Jogador 2..."
            else:
                remaining = COUNTDOWN_SECONDS - (time.time() - game_state["countdown_start"])
                if remaining > 0:
                    msg = f"A partida começa em {int(remaining) + 1}..."
                else: msg = "Iniciando..."
        elif game_state["match_over"]:
            msg = f"FIM DE JOGO! {game_state['winner']} VENCEU!"
        else:
            winner_text = game_state.get('winner_name', 'Aguardando')
            # Mensagem muda se for espectador ou jogador
            if not is_spectator and PLAYER_NUM == "1":
                msg = f"Vencedor: {winner_text}! Pressione ESPAÇO para a próxima rodada."
            else:
                msg = f"Vencedor: {winner_text}! Aguardando o Jogador 1 iniciar."
        
        if msg:
            surf = font_info.render(msg, True, COLOR_WHITE)
            surface.blit(surf, surf.get_rect(center=(SCREEN_WIDTH/2, TOP_PANEL_HEIGHT/2)))

# --- Função Principal ---
def main():
    global is_spectator, PLAYER_NUM, PLAYER_ID, PLAYER_NAME
    global TOPIC_BASE, TOPIC_CONNECTIONS, TOPIC_PLAYER_CONNECTION, TOPIC_MOVEMENTS, TOPIC_CONTROL, game_state
    
    if len(sys.argv) != 3:
        print("Uso: python tron_game.py <modo (1-4 ou 'spec')> <nome_da_sala>")
        sys.exit(1)
        
    mode = sys.argv[1].lower()
    room_name = sys.argv[2]
    
    client_id_suffix = random.randint(1000, 9999)
    caption = "TRON"
    
    if mode == "spec":
        is_spectator = True
        client_id = f"espectador_{client_id_suffix}"
        caption = "TRON - Modo Espectador"
    elif mode in PLAYER_CONFIG:
        is_spectator = False
        PLAYER_NUM = mode
        PLAYER_ID = f"player_{PLAYER_NUM}"
        PLAYER_NAME = PLAYER_CONFIG[PLAYER_NUM]["name"]
        client_id = f"{PLAYER_ID}_{client_id_suffix}"
        caption = f"TRON - {PLAYER_NAME}"
    else:
        print(f"Erro: Modo '{mode}' inválido. Escolha um número de jogador (1-4) ou 'spec' para espectador.")
        sys.exit(1)

    TOPIC_BASE = f"jogo/tron/{room_name}"
    TOPIC_CONNECTIONS = f"{TOPIC_BASE}/conexoes"
    TOPIC_MOVEMENTS = f"{TOPIC_BASE}/movimentos"
    TOPIC_CONTROL = f"{TOPIC_BASE}/controle"
    if not is_spectator:
        TOPIC_PLAYER_CONNECTION = f"{TOPIC_CONNECTIONS}/{PLAYER_ID}"

    client = mqtt.Client(client_id=client_id)
    client.on_connect = on_connect
    client.on_message = on_message
    
    if not is_spectator:
        client.will_set(TOPIC_PLAYER_CONNECTION, payload="", retain=True)

    try:
        client.connect(BROKER_ADDRESS, PORT, 60)
    except Exception as e:
        print(f"Não foi possível conectar ao broker: {e}")
        sys.exit(1)
    
    client.loop_start()

    # Apenas jogadores anunciam sua presença
    if not is_spectator:
        join_payload = json.dumps({
            "type": "join", "player_id": PLAYER_ID, "player_num": PLAYER_NUM,
            "name": PLAYER_NAME, "color_hex": PLAYER_CONFIG[PLAYER_NUM]["color_hex"]
        })
        client.publish(TOPIC_PLAYER_CONNECTION, join_payload, retain=True)

    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption(caption)
    clock = pygame.time.Clock()
    font_score = pygame.font.Font(None, 28)
    font_info = pygame.font.Font(None, 32)
    
    running = True
    while running:
        is_host = (sorted(game_state["players"].keys())[0] == PLAYER_ID) if not is_spectator and game_state["players"] else False
        
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            
            # Apenas processa inputs se não for espectador
            if not is_spectator:
                if event.type == pygame.KEYDOWN and not game_state["game_over"]:
                    direction = game_state["players"][PLAYER_ID]["direction"]
                    new_direction = None
                    if event.key == pygame.K_UP and direction != "down": new_direction = "up"
                    elif event.key == pygame.K_DOWN and direction != "up": new_direction = "down"
                    elif event.key == pygame.K_LEFT and direction != "right": new_direction = "left"
                    elif event.key == pygame.K_RIGHT and direction != "left": new_direction = "right"
                    
                    if new_direction:
                        payload = json.dumps({"player_id": PLAYER_ID, "direction": new_direction})
                        client.publish(TOPIC_MOVEMENTS, payload)
                
                if event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE and game_state["game_over"] and not game_state["lobby_phase"] and PLAYER_NUM == "1":
                    payload = json.dumps({"action": "start_round", "winner": game_state.get("winner")})
                    client.publish(TOPIC_CONTROL, payload)

        if game_state["lobby_phase"] and len(game_state["players"]) >= 2:
            if time.time() - game_state["countdown_start"] > COUNTDOWN_SECONDS:
                if is_host: # Apenas o host (que é um jogador) pode iniciar
                    payload = json.dumps({"action": "start_round"})
                    client.publish(TOPIC_CONTROL, payload)
                game_state["lobby_phase"] = False
        
        if not game_state["game_over"]:
            all_trails = [seg for pid, p in game_state["players"].items() for seg in p["trail"]]
            
            for p_id, p_data in game_state["players"].items():
                if not p_data["alive"]: continue
                p_data["trail"].append(list(p_data["pos"]))
                if p_data["direction"] == "up": p_data["pos"][1] -= 1
                elif p_data["direction"] == "down": p_data["pos"][1] += 1
                elif p_data["direction"] == "left": p_data["pos"][0] -= 1
                elif p_data["direction"] == "right": p_data["pos"][0] += 1
                
                head = p_data["pos"]
                if not (0 <= head[0] < GRID_WIDTH and 0 <= head[1] < GRID_HEIGHT) or head in all_trails:
                    p_data["alive"] = False
            
            alive_players = [p for p in game_state["players"].values() if p["alive"]]
            if len(alive_players) <= 1:
                game_state["game_over"] = True
                if alive_players:
                    game_state["winner"] = alive_players[0]["id"]
                    game_state["winner_name"] = alive_players[0]["name"]
                else: game_state["winner"], game_state["winner_name"] = None, "Empate"

        draw_elements(screen, font_score, font_info)
        pygame.display.flip()
        clock.tick(30)

    # Apenas jogadores limpam sua presença ao sair
    if not is_spectator:
        client.publish(TOPIC_PLAYER_CONNECTION, payload="", retain=True)
        time.sleep(0.1)
    
    client.loop_stop()
    client.disconnect()
    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()

