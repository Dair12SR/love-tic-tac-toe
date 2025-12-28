from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import json
import random
import string
from typing import Dict, List, Optional
from datetime import datetime

app = FastAPI()

# Modelo de sala mejorado
class Room:
    def __init__(self, room_id: str, n: int, k: int, creator_name: str):
        self.room_id = room_id
        self.n = n
        self.k = k
        self.players: Dict[WebSocket, str] = {}  # {websocket: nombre}
        self.roles: Dict[WebSocket, str] = {}     # {websocket: 'X' o 'O'}
        self.board = [['' for _ in range(n)] for _ in range(n)]
        self.current_turn = 'X'  # Siempre empieza X
        self.game_over = False
        self.winner_symbol = None
        self.round_number = 1
        
        # Marcador por nombre de jugador
        self.score: Dict[str, int] = {}  # {nombre: victorias}
        self.draws = 0
        
        # Historial de rondas
        self.history: List[Dict] = []  # [{round, winner_name, winner_symbol, text}]
        
    def add_player(self, websocket: WebSocket, name: str) -> bool:
        if len(self.players) >= 2:
            return False
        self.players[websocket] = name
        
        # Inicializar score para este jugador si no existe
        if name not in self.score:
            self.score[name] = 0
        
        # Si es el segundo jugador, asignar roles aleatorios
        if len(self.players) == 2:
            self.assign_random_roles()
        
        return True
    
    def assign_random_roles(self):
        """Asigna X y O aleatoriamente a los dos jugadores"""
        player_list = list(self.players.keys())
        random.shuffle(player_list)
        
        self.roles[player_list[0]] = 'X'
        self.roles[player_list[1]] = 'O'
        
        self.current_turn = 'X'  # Siempre empieza X
    
    def get_player_name_by_symbol(self, symbol: str) -> Optional[str]:
        """Obtiene el nombre del jugador que tiene el símbolo dado"""
        for ws, sym in self.roles.items():
            if sym == symbol:
                return self.players[ws]
        return None
    
    def get_current_turn_name(self) -> str:
        """Obtiene el nombre del jugador al que le toca"""
        return self.get_player_name_by_symbol(self.current_turn)
    
    def remove_player(self, websocket: WebSocket):
        if websocket in self.players:
            del self.players[websocket]
        if websocket in self.roles:
            del self.roles[websocket]
    
    def make_move(self, websocket: WebSocket, row: int, col: int) -> dict:
        if self.game_over:
            return {"error": "Game is over"}
        
        if len(self.players) < 2:
            return {"error": "Waiting for second player"}
        
        symbol = self.roles.get(websocket)
        if symbol != self.current_turn:
            return {"error": "Not your turn"}
        
        if row < 0 or row >= self.n or col < 0 or col >= self.n:
            return {"error": "Invalid position"}
        
        if self.board[row][col] != '':
            return {"error": "Cell already occupied"}
        
        # Realizar movimiento
        self.board[row][col] = symbol
        player_name = self.players[websocket]
        
        # Verificar victoria
        if self.check_winner(row, col, symbol):
            self.game_over = True
            self.winner_symbol = symbol
            
            # Actualizar marcador por nombre
            self.score[player_name] = self.score.get(player_name, 0) + 1
            
            # Agregar al historial
            self.history.append({
                "round": self.round_number,
                "winner_name": player_name,
                "winner_symbol": symbol,
                "text": f"Ronda {self.round_number}: ganó {player_name} ({symbol})"
            })
            
            return {
                "action": "move",
                "row": row,
                "col": col,
                "symbol": symbol,
                "winner": symbol,
                "winner_name": player_name,
                "game_over": True,
                "score": self.get_score_dict(),
                "history": self.history
            }
        
        # Verificar empate
        if self.is_board_full():
            self.game_over = True
            self.draws += 1
            
            # Agregar al historial
            self.history.append({
                "round": self.round_number,
                "winner_name": None,
                "winner_symbol": None,
                "text": f"Ronda {self.round_number}: empate"
            })
            
            return {
                "action": "move",
                "row": row,
                "col": col,
                "symbol": symbol,
                "draw": True,
                "game_over": True,
                "score": self.get_score_dict(),
                "history": self.history
            }
        
        # Cambiar turno
        self.current_turn = 'O' if self.current_turn == 'X' else 'X'
        
        return {
            "action": "move",
            "row": row,
            "col": col,
            "symbol": symbol,
            "next_turn": self.current_turn,
            "next_turn_name": self.get_current_turn_name()
        }
    
    def check_winner(self, row: int, col: int, symbol: str) -> bool:
        directions = [(0, 1), (1, 0), (1, 1), (1, -1)]
        
        for dr, dc in directions:
            count = 1
            
            r, c = row + dr, col + dc
            while 0 <= r < self.n and 0 <= c < self.n and self.board[r][c] == symbol:
                count += 1
                r += dr
                c += dc
            
            r, c = row - dr, col - dc
            while 0 <= r < self.n and 0 <= c < self.n and self.board[r][c] == symbol:
                count += 1
                r -= dr
                c -= dc
            
            if count >= self.k:
                return True
        
        return False
    
    def is_board_full(self) -> bool:
        for row in self.board:
            if '' in row:
                return False
        return True
    
    def reset_game(self):
        """Reinicia el tablero para una nueva ronda"""
        self.board = [['' for _ in range(self.n)] for _ in range(self.n)]
        self.game_over = False
        self.winner_symbol = None
        self.round_number += 1
        
        # Reasignar roles aleatoriamente
        if len(self.players) == 2:
            self.assign_random_roles()
    
    def get_score_dict(self) -> dict:
        """Retorna el marcador en formato dict"""
        return {
            "player_scores": self.score,
            "draws": self.draws
        }
    
    def get_roles_dict(self) -> dict:
        """Retorna los roles actuales mapeados por nombre"""
        result = {}
        for ws, symbol in self.roles.items():
            name = self.players[ws]
            result[name] = symbol
        return result

rooms: Dict[str, Room] = {}

def generate_room_code() -> str:
    while True:
        code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        if code not in rooms:
            return code

@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, n: int = 5, k: int = 4, name: str = "Jugador"):
    await websocket.accept()
    
    # Crear o unirse a sala
    if room_id not in rooms:
        rooms[room_id] = Room(room_id, n, k, name)
    
    room = rooms[room_id]
    
    if not room.add_player(websocket, name):
        await websocket.send_json({"error": "Room is full"})
        await websocket.close()
        return
    
    player_symbol = room.roles.get(websocket, None)
    player_number = len(room.players)
    
    # Enviar confirmación de unión
    await websocket.send_json({
        "action": "joined",
        "room_id": room_id,
        "your_name": name,
        "symbol": player_symbol,
        "player_number": player_number,
        "n": room.n,
        "k": room.k,
        "current_turn": room.current_turn,
        "current_turn_name": room.get_current_turn_name()
    })
    
    # Notificar a todos los jugadores
    for player_ws in room.players.keys():
        # Obtener nombres de todos los jugadores
        player_names = list(room.players.values())
        other_players = [n for n in player_names if n != room.players[player_ws]]
        
        await player_ws.send_json({
            "action": "player_count",
            "count": len(room.players),
            "ready": len(room.players) == 2,
            "players": player_names,
            "other_player": other_players[0] if other_players else None
        })
    
    # Si ya hay 2 jugadores, enviar roles e info de ronda
    if len(room.players) == 2:
        roles_dict = room.get_roles_dict()
        
        for player_ws in room.players.keys():
            await player_ws.send_json({
                "action": "roles_assigned",
                "roles": roles_dict,
                "round": room.round_number,
                "current_turn": room.current_turn,
                "current_turn_name": room.get_current_turn_name(),
                "score": room.get_score_dict(),
                "history": room.history
            })
    
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message["action"] == "move":
                result = room.make_move(websocket, message["row"], message["col"])
                
                # Enviar resultado a todos los jugadores
                for player_ws in room.players.keys():
                    await player_ws.send_json(result)
            
            elif message["action"] == "reset":
                room.reset_game()
                roles_dict = room.get_roles_dict()
                
                # Enviar nueva ronda a todos
                for player_ws in room.players.keys():
                    await player_ws.send_json({
                        "action": "reset",
                        "roles": roles_dict,
                        "round": room.round_number,
                        "current_turn": room.current_turn,
                        "current_turn_name": room.get_current_turn_name(),
                        "score": room.get_score_dict(),
                        "history": room.history
                    })
    
    except WebSocketDisconnect:
        room.remove_player(websocket)
        
        for player_ws in room.players.keys():
            await player_ws.send_json({
                "action": "player_disconnected",
                "count": len(room.players)
            })
        
        if len(room.players) == 0:
            del rooms[room_id]

@app.get("/create_room")
async def create_room(n: int = 5, k: int = 4):
    room_code = generate_room_code()
    return {"room_code": room_code, "n": n, "k": k}

@app.get("/", response_class=HTMLResponse)
async def read_root():
    return HTML_CONTENT

# HTML completo con todas las mejoras
HTML_CONTENT = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Love Tic-Tac-Toe 💕</title>
    <style>
        :root {
            --primary: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            --secondary: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            --success: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%);
            --accent: #ff6b9d;
            --bg-gradient: linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%);
            --glass-bg: rgba(255, 255, 255, 0.1);
            --glass-border: rgba(255, 255, 255, 0.18);
            --text-light: #ffffff;
            --text-muted: rgba(255, 255, 255, 0.7);
            --shadow: 0 8px 32px rgba(31, 38, 135, 0.37);
        }

        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: var(--bg-gradient);
            color: var(--text-light);
            min-height: 100vh;
            overflow-x: hidden;
        }

        .background {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            overflow: hidden;
            z-index: -1;
        }

        .bubble {
            position: absolute;
            bottom: -100px;
            background: radial-gradient(circle, rgba(255, 107, 157, 0.3) 0%, rgba(102, 126, 234, 0.1) 100%);
            border-radius: 50%;
            opacity: 0.5;
            animation: rise 15s infinite ease-in;
        }

        .bubble:nth-child(1) { width: 80px; height: 80px; left: 10%; animation-duration: 12s; }
        .bubble:nth-child(2) { width: 120px; height: 120px; left: 30%; animation-duration: 18s; animation-delay: 2s; }
        .bubble:nth-child(3) { width: 60px; height: 60px; left: 50%; animation-duration: 14s; animation-delay: 4s; }
        .bubble:nth-child(4) { width: 100px; height: 100px; left: 70%; animation-duration: 16s; animation-delay: 1s; }
        .bubble:nth-child(5) { width: 90px; height: 90px; left: 85%; animation-duration: 20s; animation-delay: 3s; }

        @keyframes rise {
            0% { bottom: -100px; transform: translateX(0); }
            50% { transform: translateX(100px); }
            100% { bottom: 110vh; transform: translateX(-100px); }
        }

        .container {
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .glass-card {
            background: var(--glass-bg);
            backdrop-filter: blur(20px);
            -webkit-backdrop-filter: blur(20px);
            border-radius: 24px;
            border: 1px solid var(--glass-border);
            box-shadow: var(--shadow);
            padding: 40px 30px;
            animation: fadeIn 0.5s ease;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(-20px); }
            to { opacity: 1; transform: translateY(0); }
        }

        .screen {
            display: none;
            width: 100%;
        }

        .screen.active {
            display: block;
        }

        .title {
            font-size: 2.5rem;
            font-weight: 700;
            text-align: center;
            margin-bottom: 10px;
            background: var(--secondary);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .subtitle {
            text-align: center;
            color: var(--text-muted);
            margin-bottom: 30px;
            font-size: 1rem;
        }

        /* Modal de nombre */
        .name-modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.8);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 2000;
            padding: 20px;
        }

        .name-modal.hidden {
            display: none;
        }

        .name-modal-content {
            max-width: 400px;
            width: 100%;
        }

        .name-input-group {
            margin-bottom: 20px;
        }

        .name-input-group label {
            display: block;
            margin-bottom: 10px;
            color: var(--text-muted);
            font-size: 0.95rem;
        }

        .name-input-group input {
            width: 100%;
            padding: 15px;
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid var(--glass-border);
            border-radius: 12px;
            color: var(--text-light);
            font-size: 1.1rem;
        }

        .name-input-group input:focus {
            outline: none;
            border-color: var(--accent);
        }

        .config-section {
            margin-bottom: 30px;
        }

        .config-section h3 {
            font-size: 1.1rem;
            margin-bottom: 15px;
            color: var(--text-light);
        }

        .config-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
        }

        .config-row label {
            color: var(--text-muted);
            font-size: 0.95rem;
        }

        .config-row input {
            width: 80px;
            padding: 8px 12px;
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid var(--glass-border);
            border-radius: 12px;
            color: var(--text-light);
            font-size: 1rem;
            text-align: center;
        }

        .config-row input:focus {
            outline: none;
            border-color: var(--accent);
        }

        .button-group {
            display: flex;
            flex-direction: column;
            gap: 15px;
            margin-bottom: 20px;
        }

        .btn {
            padding: 15px 30px;
            border: none;
            border-radius: 16px;
            font-size: 1.1rem;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s ease;
            box-shadow: 0 4px 15px rgba(0, 0, 0, 0.2);
        }

        .btn-primary { background: var(--primary); color: white; }
        .btn-secondary { background: var(--secondary); color: white; }
        .btn-success { background: var(--success); color: white; }
        .btn-reset { background: linear-gradient(135deg, #ffecd2 0%, #fcb69f 100%); color: #333; }
        .btn-exit { background: rgba(255, 255, 255, 0.1); color: white; border: 1px solid var(--glass-border); }

        .btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(0, 0, 0, 0.3);
        }

        .btn:active {
            transform: translateY(0);
        }

        .btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
        }

        .join-form {
            margin-top: 20px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }

        .join-form.hidden {
            display: none;
        }

        .join-form input {
            padding: 15px;
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid var(--glass-border);
            border-radius: 12px;
            color: var(--text-light);
            font-size: 1.1rem;
            text-align: center;
            text-transform: uppercase;
        }

        .join-form input::placeholder {
            color: var(--text-muted);
        }

        .join-form input:focus {
            outline: none;
            border-color: var(--accent);
        }

        .room-info {
            text-align: center;
            margin-top: 20px;
        }

        .room-info.hidden {
            display: none;
        }

        .room-code {
            font-size: 2rem;
            font-weight: 700;
            letter-spacing: 8px;
            color: var(--accent);
            margin: 15px 0;
            padding: 15px;
            background: rgba(255, 107, 157, 0.2);
            border-radius: 12px;
        }

        .info-text {
            color: var(--text-muted);
            font-size: 0.9rem;
            margin-bottom: 20px;
        }

        .waiting-indicator {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 15px;
        }

        .spinner {
            width: 40px;
            height: 40px;
            border: 4px solid rgba(255, 255, 255, 0.1);
            border-top: 4px solid var(--accent);
            border-radius: 50%;
            animation: spin 1s linear infinite;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        /* Layout del juego con panel lateral */
        .game-layout {
            display: flex;
            gap: 30px;
            max-width: 1200px;
            margin: 0 auto;
        }

        .game-main {
            flex: 1;
            min-width: 0;
        }

        .game-sidebar {
            width: 320px;
            flex-shrink: 0;
        }

        .game-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
            flex-wrap: wrap;
            gap: 15px;
            background: var(--glass-bg);
            backdrop-filter: blur(20px);
            padding: 20px;
            border-radius: 20px;
            border: 1px solid var(--glass-border);
        }

        .player-info {
            display: flex;
            flex-direction: column;
            gap: 5px;
        }

        .player-name {
            font-size: 1.1rem;
            font-weight: 600;
            color: var(--text-light);
        }

        .player-role {
            font-size: 0.85rem;
            color: var(--text-muted);
        }

        .symbol-badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 20px;
            font-weight: 700;
            font-size: 0.9rem;
        }

        .symbol-badge.x {
            background: rgba(102, 126, 234, 0.3);
            color: #667eea;
        }

        .symbol-badge.o {
            background: rgba(245, 87, 108, 0.3);
            color: #f5576c;
        }

        .turn-indicator {
            text-align: center;
            padding: 15px;
            background: rgba(255, 107, 157, 0.2);
            border-radius: 16px;
        }

        .turn-text {
            font-size: 1.1rem;
            font-weight: 600;
            color: var(--text-light);
        }

        .board {
            display: grid;
            gap: 10px;
            margin: 0 auto 30px;
            max-width: 600px;
            background: rgba(255, 255, 255, 0.05);
            padding: 15px;
            border-radius: 20px;
        }

        .cell {
            aspect-ratio: 1;
            background: rgba(255, 255, 255, 0.1);
            border: 2px solid var(--glass-border);
            border-radius: 16px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 2rem;
            font-weight: 700;
            cursor: pointer;
            transition: all 0.3s ease;
        }

        .cell:hover:not(.occupied) {
            background: rgba(255, 107, 157, 0.2);
            border-color: var(--accent);
            transform: scale(1.05);
        }

        .cell.occupied {
            cursor: not-allowed;
        }

        .cell.x {
            color: #667eea;
            animation: popIn 0.3s ease;
        }

        .cell.o {
            color: #f5576c;
            animation: popIn 0.3s ease;
        }

        @keyframes popIn {
            0% { transform: scale(0); opacity: 0; }
            50% { transform: scale(1.2); }
            100% { transform: scale(1); opacity: 1; }
        }

        .game-footer {
            display: flex;
            gap: 15px;
            justify-content: center;
        }

        /* Panel lateral: Marcador + Historial */
        .sidebar-card {
            background: var(--glass-bg);
            backdrop-filter: blur(20px);
            border-radius: 20px;
            border: 1px solid var(--glass-border);
            padding: 25px;
            margin-bottom: 20px;
        }

        .sidebar-title {
            font-size: 1.3rem;
            font-weight: 700;
            margin-bottom: 20px;
            background: var(--primary);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .score-item {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 0;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }

        .score-item:last-child {
            border-bottom: none;
        }

        .score-label {
            font-size: 1rem;
            color: var(--text-light);
        }

        .score-value {
            font-size: 1.5rem;
            font-weight: 700;
            color: var(--accent);
        }

        .history-list {
            max-height: 300px;
            overflow-y: auto;
            padding-right: 10px;
        }

        .history-list::-webkit-scrollbar {
            width: 6px;
        }

        .history-list::-webkit-scrollbar-track {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 10px;
        }

        .history-list::-webkit-scrollbar-thumb {
            background: rgba(255, 107, 157, 0.5);
            border-radius: 10px;
        }

        .history-item {
            padding: 12px 15px;
            background: rgba(255, 255, 255, 0.05);
            border-radius: 12px;
            margin-bottom: 10px;
            font-size: 0.95rem;
            color: var(--text-muted);
            animation: slideIn 0.3s ease;
        }

        @keyframes slideIn {
            from {
                opacity: 0;
                transform: translateX(-20px);
            }
            to {
                opacity: 1;
                transform: translateX(0);
            }
        }

        .history-item.win {
            border-left: 3px solid #4ade80;
        }

        .history-item.draw {
            border-left: 3px solid #fbbf24;
        }

        /* Banner de nueva ronda */
        .round-banner {
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: var(--glass-bg);
            backdrop-filter: blur(30px);
            padding: 40px 50px;
            border-radius: 24px;
            border: 2px solid var(--glass-border);
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
            z-index: 1500;
            text-align: center;
            animation: bannerPop 0.5s ease;
        }

        .round-banner.hidden {
            display: none;
        }

        @keyframes bannerPop {
            0% { transform: translate(-50%, -50%) scale(0.5); opacity: 0; }
            100% { transform: translate(-50%, -50%) scale(1); opacity: 1; }
        }

        .round-banner h2 {
            font-size: 2rem;
            margin-bottom: 20px;
            color: var(--accent);
        }

        .round-banner p {
            font-size: 1.2rem;
            margin-bottom: 10px;
            color: var(--text-light);
        }

        /* Modal de resultado */
        .modal {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: rgba(0, 0, 0, 0.7);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 1000;
            padding: 20px;
        }

        .modal.hidden {
            display: none;
        }

        .modal-content {
            text-align: center;
            max-width: 400px;
            width: 100%;
        }

        .result-icon {
            font-size: 5rem;
            margin-bottom: 20px;
            animation: bounce 0.6s ease;
        }

        @keyframes bounce {
            0%, 100% { transform: translateY(0); }
            50% { transform: translateY(-20px); }
        }

        .result-text {
            font-size: 2rem;
            margin-bottom: 10px;
        }

        .result-subtitle {
            color: var(--text-muted);
            margin-bottom: 30px;
        }

        /* Responsive */
        @media (max-width: 900px) {
            .game-layout {
                flex-direction: column;
            }

            .game-sidebar {
                width: 100%;
            }
        }

        @media (max-width: 600px) {
            .container { padding: 15px; }
            .glass-card { padding: 30px 20px; }
            .title { font-size: 2rem; }
            .board { gap: 8px; padding: 10px; }
            .cell { font-size: 1.5rem; border-radius: 12px; }
            .game-header { justify-content: center; }
        }

        @media (max-width: 400px) {
            .cell { font-size: 1.2rem; }
            .board { gap: 6px; }
        }
    </style>
</head>
<body>
    <div class="background">
        <div class="bubble"></div>
        <div class="bubble"></div>
        <div class="bubble"></div>
        <div class="bubble"></div>
        <div class="bubble"></div>
    </div>

    <!-- Modal de nombre -->
    <div id="name-modal" class="name-modal">
        <div class="name-modal-content glass-card">
            <h1 class="title">💕 Bienvenido</h1>
            <p class="subtitle">Por favor, ingresa tu nombre para jugar</p>
            
            <div class="name-input-group">
                <label for="player-name-input">Tu nombre:</label>
                <input type="text" id="player-name-input" placeholder="Ej: Aldair, Silvia..." maxlength="20">
            </div>

            <button class="btn btn-primary" id="save-name-btn">Continuar</button>
        </div>
    </div>

    <div class="container">
        <div id="welcome-screen" class="screen active">
            <div class="glass-card">
                <h1 class="title">💕 Love Tic-Tac-Toe</h1>
                <p class="subtitle">Juego en línea para dos personas</p>
                
                <div class="player-greeting">
                    <p style="text-align: center; margin-bottom: 20px; font-size: 1.1rem;">
                        Hola, <strong id="greeting-name">Jugador</strong> 👋
                    </p>
                </div>

                <div class="config-section">
                    <h3>Configuración del tablero</h3>
                    <div class="config-row">
                        <label>Tamaño (NxN):</label>
                        <input type="number" id="board-size" min="3" max="15" value="5">
                    </div>
                    <div class="config-row">
                        <label>Fichas para ganar (K):</label>
                        <input type="number" id="win-condition" min="3" max="10" value="4">
                    </div>
                </div>

                <div class="button-group">
                    <button class="btn btn-primary" id="create-room-btn" disabled>🎮 Crear Sala</button>
                    <button class="btn btn-secondary" id="join-room-btn" disabled>🔗 Unirse a Sala</button>
                </div>

                <div id="join-form" class="join-form hidden">
                    <input type="text" id="room-code-input" placeholder="Código de sala (ej: ABC123)" maxlength="6">
                    <button class="btn btn-success" id="join-confirm-btn">Conectar</button>
                </div>

                <div id="room-info" class="room-info hidden">
                    <p>🎯 Código de sala:</p>
                    <div class="room-code" id="room-code-display"></div>
                    <p class="info-text">Comparte este código con tu pareja</p>
                    <div class="waiting-indicator">
                        <div class="spinner"></div>
                        <p>Esperando al segundo jugador...</p>
                    </div>
                </div>
            </div>
        </div>

        <div id="game-screen" class="screen">
            <div class="game-layout">
                <div class="game-main">
                    <div class="game-header">
                        <div class="player-info">
                            <div class="player-name">Tú: <span id="your-name">-</span></div>
                            <div class="player-role">
                                <span class="symbol-badge" id="your-symbol-badge">-</span>
                            </div>
                        </div>

                        <div class="turn-indicator">
                            <div class="turn-text" id="turn-display">Turno de X</div>
                        </div>

                        <div class="player-info">
                            <div class="player-name">Rival: <span id="rival-name">-</span></div>
                            <div class="player-role">
                                <span class="symbol-badge" id="rival-symbol-badge">-</span>
                            </div>
                        </div>
                    </div>

                    <div id="game-board" class="board"></div>

                    <div class="game-footer">
                        <button class="btn btn-reset" id="reset-btn">🔄 Nueva Ronda</button>
                        <button class="btn btn-exit" id="exit-btn">🚪 Salir</button>
                    </div>
                </div>

                <div class="game-sidebar">
                    <!-- Marcador -->
                    <div class="sidebar-card">
                        <h3 class="sidebar-title">🏆 Marcador</h3>
                        <div id="scoreboard">
                            <div class="score-item">
                                <span class="score-label" id="score-player1-label">Jugador 1</span>
                                <span class="score-value" id="score-player1-value">0</span>
                            </div>
                            <div class="score-item">
                                <span class="score-label" id="score-player2-label">Jugador 2</span>
                                <span class="score-value" id="score-player2-value">0</span>
                            </div>
                            <div class="score-item">
                                <span class="score-label">Empates</span>
                                <span class="score-value" id="score-draws">0</span>
                            </div>
                        </div>
                    </div>

                    <!-- Historial -->
                    <div class="sidebar-card">
                        <h3 class="sidebar-title">📜 Historial</h3>
                        <div class="history-list" id="history-list">
                            <p style="text-align: center; color: var(--text-muted); font-size: 0.9rem;">
                                No hay partidas aún
                            </p>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Banner de nueva ronda -->
        <div id="round-banner" class="round-banner hidden">
            <h2 id="round-banner-title">🎮 Ronda 1</h2>
            <p id="round-banner-roles"></p>
            <p id="round-banner-starter"></p>
        </div>

        <!-- Modal de resultado -->
        <div id="result-modal" class="modal hidden">
            <div class="modal-content glass-card">
                <div id="result-icon" class="result-icon">🎉</div>
                <h2 id="result-text" class="result-text">¡Victoria!</h2>
                <p id="result-subtitle" class="result-subtitle"></p>
                <button class="btn btn-primary" id="play-again-btn">Nueva Ronda</button>
            </div>
        </div>
    </div>

    <script>
        const gameState = {
            ws: null,
            roomId: null,
            playerName: null,
            mySymbol: null,
            rivalName: null,
            rivalSymbol: null,
            boardSize: 5,
            winCondition: 4,
            currentTurn: 'X',
            currentTurnName: null,
            gameOver: false,
            roundNumber: 1,
            roles: {}
        };

        // Elementos DOM
        const nameModal = document.getElementById('name-modal');
        const playerNameInput = document.getElementById('player-name-input');
        const saveNameBtn = document.getElementById('save-name-btn');
        const greetingName = document.getElementById('greeting-name');
        const welcomeScreen = document.getElementById('welcome-screen');
        const gameScreen = document.getElementById('game-screen');
        const createRoomBtn = document.getElementById('create-room-btn');
        const joinRoomBtn = document.getElementById('join-room-btn');
        const joinForm = document.getElementById('join-form');
        const joinConfirmBtn = document.getElementById('join-confirm-btn');
        const roomCodeInput = document.getElementById('room-code-input');
        const boardSizeInput = document.getElementById('board-size');
        const winConditionInput = document.getElementById('win-condition');
        const roomInfo = document.getElementById('room-info');
        const roomCodeDisplay = document.getElementById('room-code-display');
        const gameBoard = document.getElementById('game-board');
        const yourName = document.getElementById('your-name');
        const yourSymbolBadge = document.getElementById('your-symbol-badge');
        const rivalName = document.getElementById('rival-name');
        const rivalSymbolBadge = document.getElementById('rival-symbol-badge');
        const turnDisplay = document.getElementById('turn-display');
        const resetBtn = document.getElementById('reset-btn');
        const exitBtn = document.getElementById('exit-btn');
        const resultModal = document.getElementById('result-modal');
        const resultIcon = document.getElementById('result-icon');
        const resultText = document.getElementById('result-text');
        const resultSubtitle = document.getElementById('result-subtitle');
        const playAgainBtn = document.getElementById('play-again-btn');
        const roundBanner = document.getElementById('round-banner');
        const roundBannerTitle = document.getElementById('round-banner-title');
        const roundBannerRoles = document.getElementById('round-banner-roles');
        const roundBannerStarter = document.getElementById('round-banner-starter');

        // Eventos
        saveNameBtn.addEventListener('click', saveName);
        playerNameInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') saveName();
        });
        createRoomBtn.addEventListener('click', createRoom);
        joinRoomBtn.addEventListener('click', () => joinForm.classList.toggle('hidden'));
        joinConfirmBtn.addEventListener('click', joinRoom);
        resetBtn.addEventListener('click', resetGame);
        exitBtn.addEventListener('click', exitGame);
        playAgainBtn.addEventListener('click', () => {
            resultModal.classList.add('hidden');
            resetGame();
        });

        // Guardar nombre
        function saveName() {
            const name = playerNameInput.value.trim();
            if (!name || name.length < 2) {
                alert('Por favor ingresa un nombre válido (mínimo 2 caracteres)');
                return;
            }

            gameState.playerName = name;
            greetingName.textContent = name;
            nameModal.classList.add('hidden');
            
            // Habilitar botones
            createRoomBtn.disabled = false;
            joinRoomBtn.disabled = false;
        }

        async function createRoom() {
            const n = parseInt(boardSizeInput.value);
            const k = parseInt(winConditionInput.value);
            
            if (k > n) {
                alert('La condición de victoria (K) no puede ser mayor que el tamaño del tablero (N)');
                return;
            }
            
            gameState.boardSize = n;
            gameState.winCondition = k;
            
            try {
                const response = await fetch(`/create_room?n=${n}&k=${k}`);
                const data = await response.json();
                
                gameState.roomId = data.room_code;
                roomCodeDisplay.textContent = data.room_code;
                roomInfo.classList.remove('hidden');
                
                connectWebSocket(data.room_code, n, k);
                
            } catch (error) {
                console.error('Error creating room:', error);
                alert('Error al crear la sala');
            }
        }

        function joinRoom() {
            const code = roomCodeInput.value.trim().toUpperCase();
            if (code.length !== 6) {
                alert('El código debe tener 6 caracteres');
                return;
            }
            
            const n = parseInt(boardSizeInput.value);
            const k = parseInt(winConditionInput.value);
            
            gameState.roomId = code;
            gameState.boardSize = n;
            gameState.winCondition = k;
            
            connectWebSocket(code, n, k);
        }

        function connectWebSocket(roomId, n, k) {
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const wsUrl = `${protocol}//${window.location.host}/ws/${roomId}?n=${n}&k=${k}&name=${encodeURIComponent(gameState.playerName)}`;
            gameState.ws = new WebSocket(wsUrl);
            
            gameState.ws.onopen = () => console.log('Conectado');
            gameState.ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                handleServerMessage(data);
            };
            gameState.ws.onerror = (error) => {
                console.error('WebSocket error:', error);
                alert('Error de conexión');
            };
            gameState.ws.onclose = () => console.log('Desconectado');
        }

        function handleServerMessage(data) {
            console.log('Mensaje:', data);
            
            switch(data.action) {
                case 'joined':
                    gameState.mySymbol = data.symbol;
                    gameState.boardSize = data.n;
                    gameState.winCondition = data.k;
                    gameState.currentTurn = data.current_turn;
                    gameState.currentTurnName = data.current_turn_name;
                    yourName.textContent = gameState.playerName;
                    if (data.symbol) {
                        updateSymbolBadge(yourSymbolBadge, data.symbol);
                    }
                    updateTurnIndicator();
                    break;
                    
                case 'player_count':
                    if (data.ready) {
                        welcomeScreen.classList.remove('active');
                        gameScreen.classList.add('active');
                        createBoard();
                        
                        // Actualizar nombre rival
                        if (data.other_player) {
                            gameState.rivalName = data.other_player;
                            rivalName.textContent = data.other_player;
                        }
                    }
                    break;
                    
                case 'roles_assigned':
                    gameState.roles = data.roles;
                    gameState.roundNumber = data.round;
                    gameState.currentTurn = data.current_turn;
                    gameState.currentTurnName = data.current_turn_name;
                    
                    // Actualizar símbolos
                    gameState.mySymbol = data.roles[gameState.playerName];
                    gameState.rivalSymbol = data.roles[gameState.rivalName];
                    
                    updateSymbolBadge(yourSymbolBadge, gameState.mySymbol);
                    updateSymbolBadge(rivalSymbolBadge, gameState.rivalSymbol);
                    updateTurnIndicator();
                    
                    // Actualizar marcador e historial
                    if (data.score) updateScoreboard(data.score);
                    if (data.history) updateHistory(data.history);
                    
                    // Mostrar banner de ronda
                    showRoundBanner(data.round, data.roles, data.current_turn_name);
                    break;
                    
                case 'move':
                    updateBoard(data.row, data.col, data.symbol);
                    
                    if (data.winner) {
                        gameState.gameOver = true;
                        showResult('win', data.winner_name, data.winner);
                        if (data.score) updateScoreboard(data.score);
                        if (data.history) updateHistory(data.history);
                    } else if (data.draw) {
                        gameState.gameOver = true;
                        showResult('draw');
                        if (data.score) updateScoreboard(data.score);
                        if (data.history) updateHistory(data.history);
                    } else {
                        gameState.currentTurn = data.next_turn;
                        gameState.currentTurnName = data.next_turn_name;
                        updateTurnIndicator();
                    }
                    break;
                    
                case 'reset':
                    clearBoard();
                    gameState.roles = data.roles;
                    gameState.roundNumber = data.round;
                    gameState.currentTurn = data.current_turn;
                    gameState.currentTurnName = data.current_turn_name;
                    gameState.gameOver = false;
                    
                    // Actualizar símbolos (pueden haber cambiado)
                    gameState.mySymbol = data.roles[gameState.playerName];
                    gameState.rivalSymbol = data.roles[gameState.rivalName];
                    
                    updateSymbolBadge(yourSymbolBadge, gameState.mySymbol);
                    updateSymbolBadge(rivalSymbolBadge, gameState.rivalSymbol);
                    updateTurnIndicator();
                    
                    if (data.score) updateScoreboard(data.score);
                    if (data.history) updateHistory(data.history);
                    
                    showRoundBanner(data.round, data.roles, data.current_turn_name);
                    break;
                    
                case 'player_disconnected':
                    alert('El otro jugador se desconectó');
                    exitGame();
                    break;
            }
        }

        function createBoard() {
            gameBoard.innerHTML = '';
            gameBoard.style.gridTemplateColumns = `repeat(${gameState.boardSize}, 1fr)`;
            
            for (let i = 0; i < gameState.boardSize * gameState.boardSize; i++) {
                const cell = document.createElement('div');
                cell.className = 'cell';
                cell.dataset.index = i;
                cell.addEventListener('click', () => handleCellClick(i));
                gameBoard.appendChild(cell);
            }
        }

        function handleCellClick(index) {
            if (gameState.gameOver) return;
            if (gameState.currentTurn !== gameState.mySymbol) return;
            
            const row = Math.floor(index / gameState.boardSize);
            const col = index % gameState.boardSize;
            
            const cell = gameBoard.children[index];
            if (cell.classList.contains('occupied')) return;
            
            gameState.ws.send(JSON.stringify({
                action: 'move',
                row: row,
                col: col
            }));
        }

        function updateBoard(row, col, symbol) {
            const index = row * gameState.boardSize + col;
            const cell = gameBoard.children[index];
            
            cell.textContent = symbol;
            cell.classList.add('occupied', symbol.toLowerCase());
        }

        function clearBoard() {
            const cells = gameBoard.getElementsByClassName('cell');
            for (let cell of cells) {
                cell.textContent = '';
                cell.classList.remove('occupied', 'x', 'o');
            }
        }

        function updateSymbolBadge(badge, symbol) {
            badge.textContent = symbol;
            badge.className = 'symbol-badge ' + symbol.toLowerCase();
        }

        function updateTurnIndicator() {
            if (gameState.currentTurnName) {
                const isMyTurn = gameState.currentTurn === gameState.mySymbol;
                turnDisplay.textContent = isMyTurn ? 
                    `¡Tu turno! (${gameState.mySymbol})` : 
                    `Turno de ${gameState.currentTurnName} (${gameState.currentTurn})`;
                turnDisplay.style.color = isMyTurn ? '#4ade80' : 'var(--text-light)';
            }
        }

        function updateScoreboard(scoreData) {
            const players = Object.keys(scoreData.player_scores);
            
            if (players.length >= 1) {
                document.getElementById('score-player1-label').textContent = players[0];
                document.getElementById('score-player1-value').textContent = scoreData.player_scores[players[0]];
            }
            
            if (players.length >= 2) {
                document.getElementById('score-player2-label').textContent = players[1];
                document.getElementById('score-player2-value').textContent = scoreData.player_scores[players[1]];
            }
            
            document.getElementById('score-draws').textContent = scoreData.draws;
        }

        function updateHistory(historyData) {
            const historyList = document.getElementById('history-list');
            
            if (historyData.length === 0) {
                historyList.innerHTML = '<p style="text-align: center; color: var(--text-muted); font-size: 0.9rem;">No hay partidas aún</p>';
                return;
            }
            
            historyList.innerHTML = '';
            
            // Mostrar en orden inverso (más reciente primero)
            for (let i = historyData.length - 1; i >= 0; i--) {
                const item = historyData[i];
                const div = document.createElement('div');
                div.className = 'history-item ' + (item.winner_name ? 'win' : 'draw');
                div.textContent = item.text;
                historyList.appendChild(div);
            }
        }

        function showRoundBanner(round, roles, starterName) {
            roundBannerTitle.textContent = `🎮 Ronda ${round}`;
            
            const players = Object.keys(roles);
            const rolesText = players.map(name => `${name} es ${roles[name]}`).join(', ');
            roundBannerRoles.textContent = rolesText;
            roundBannerStarter.textContent = `Empieza ${starterName}`;
            
            roundBanner.classList.remove('hidden');
            
            setTimeout(() => {
                roundBanner.classList.add('hidden');
            }, 3000);
        }

        function showResult(type, winnerName = null, winnerSymbol = null) {
            if (type === 'win') {
                if (winnerName === gameState.playerName) {
                    resultIcon.textContent = '🎉';
                    resultText.textContent = '¡Ganaste!';
                    resultSubtitle.textContent = `¡Felicidades ${winnerName}! Ganaste con ${winnerSymbol}`;
                } else {
                    resultIcon.textContent = '😢';
                    resultText.textContent = 'Perdiste';
                    resultSubtitle.textContent = `${winnerName} ganó con ${winnerSymbol}`;
                }
            } else {
                resultIcon.textContent = '🤝';
                resultText.textContent = '¡Empate!';
                resultSubtitle.textContent = 'Ambos jugaron muy bien';
            }
            
            resultModal.classList.remove('hidden');
        }

        function resetGame() {
            if (gameState.ws && gameState.ws.readyState === WebSocket.OPEN) {
                gameState.ws.send(JSON.stringify({ action: 'reset' }));
            }
        }

        function exitGame() {
            if (gameState.ws) gameState.ws.close();
            
            gameScreen.classList.remove('active');
            welcomeScreen.classList.add('active');
            roomInfo.classList.add('hidden');
            joinForm.classList.add('hidden');
            resultModal.classList.add('hidden');
            
            gameState.ws = null;
            gameState.roomId = null;
            gameState.mySymbol = null;
            gameState.gameOver = false;
        }

        boardSizeInput.addEventListener('change', () => {
            const n = parseInt(boardSizeInput.value);
            const k = parseInt(winConditionInput.value);
            if (k > n) winConditionInput.value = n;
        });

        winConditionInput.addEventListener('change', () => {
            const n = parseInt(boardSizeInput.value);
            const k = parseInt(winConditionInput.value);
            if (k > n) winConditionInput.value = n;
        });
    </script>
</body>
</html>
"""
