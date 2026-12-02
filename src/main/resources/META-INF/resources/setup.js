// Startseite: Spieler auswählen (Reihenfolge = Wurfreihenfolge), Modus und Regeln wählen, Match starten.
// Die Auswahl wird im sessionStorage gemerkt, damit sie nach "Hinzufügen" (Seite lädt neu) erhalten bleibt.
document.addEventListener('DOMContentLoaded', function () {
    const STORAGE_KEY = 'bullseyeblick-setup';
    const MAX_PLAYERS = 4;
    const COLORS = ['#2563eb', '#db2777', '#ea580c', '#7c3aed', '#0891b2', '#65a30d'];

    const playerList = document.getElementById('playerList');
    const emptyHint = document.getElementById('emptyHint');
    const selCount = document.getElementById('selCount');
    const matchForm = document.getElementById('matchForm');
    const playerInputs = document.getElementById('playerInputs');
    const summary = document.getElementById('summary');
    const startButton = document.getElementById('startMatchButton');
    const teamSwitch = document.getElementById('teamSwitch');
    const teamsBox = document.getElementById('teams');
    const legsValue = document.getElementById('legsValue');

    const LABELS = {
        MODE_501: '501', MODE_AROUND_THE_CLOCK: 'Around the Clock',
        STRAIGHT_IN: 'Straight In', DOUBLE_IN: 'Double In', MASTER_IN: 'Master In',
        STRAIGHT_OUT: 'Straight Out', DOUBLE_OUT: 'Double Out', MASTER_OUT: 'Master Out',
        BEST_OF: 'Best of', FIRST_TO: 'First to'
    };

    // Aktueller Zustand der Seite
    let state = {
        selected: [],          // Spieler-IDs in Wurfreihenfolge
        known: [],             // Alle Spieler-IDs beim letzten Speichern (um neue Spieler zu erkennen)
        autoSelectNew: false,  // Nach "Hinzufügen": neuen Spieler direkt auswählen
        modeType: 'MODE_501',
        startMode: 'STRAIGHT_IN',
        endMode: 'DOUBLE_OUT',
        gameType: 'FIRST_TO',
        rounds: 3,
        teamMode: false
    };

    const items = () => Array.from(playerList.querySelectorAll('.player-item'));
    const allIds = () => items().map(li => li.dataset.id);
    const nameOf = id => {
        const li = items().find(item => item.dataset.id === id);
        return li ? li.dataset.name : '';
    };

    function save() {
        try {
            state.known = allIds();
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
        } catch (e) { /* sessionStorage nicht verfügbar -> Auswahl wird nur nicht gemerkt */ }
    }

    function load() {
        try {
            const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || 'null');
            if (saved) state = Object.assign(state, saved);
        } catch (e) { /* ignorieren */ }

        // Gelöschte Spieler aus der Auswahl entfernen
        const ids = allIds();
        state.selected = state.selected.filter(id => ids.includes(id));

        // Gerade hinzugefügten Spieler automatisch auswählen
        if (state.autoSelectNew) {
            ids.filter(id => !state.known.includes(id)).forEach(id => {
                if (state.selected.length < MAX_PLAYERS) state.selected.push(id);
            });
            state.autoSelectNew = false;
        }
    }

    function render() {
        // Spielerliste
        items().forEach((li, i) => {
            const index = state.selected.indexOf(li.dataset.id);
            li.classList.toggle('sel', index >= 0);
            li.setAttribute('aria-pressed', index >= 0 ? 'true' : 'false');
            li.querySelector('.order').textContent = index >= 0 ? index + 1 : '';
            const avatar = li.querySelector('.avatar');
            avatar.textContent = (li.dataset.name || '?').charAt(0).toUpperCase();
            avatar.style.background = COLORS[i % COLORS.length];
        });
        emptyHint.style.display = items().length === 0 ? 'block' : 'none';
        selCount.textContent = `${state.selected.length} von ${items().length} ausgewählt`;

        // Modus
        const is501 = state.modeType === 'MODE_501';
        const teamMode = is501 && state.teamMode;
        matchForm.classList.toggle('atc', !is501);
        document.querySelectorAll('.mode').forEach(btn => btn.classList.toggle('sel', btn.dataset.mode === state.modeType));
        document.querySelectorAll('.seg[data-field]').forEach(seg => {
            seg.querySelectorAll('button').forEach(btn => btn.classList.toggle('on', btn.dataset.value === state[seg.dataset.field]));
        });
        legsValue.textContent = state.rounds;

        // Team-Modus: Team 1 = Spieler 1+2, Team 2 = Spieler 3+4
        teamSwitch.classList.toggle('on', state.teamMode);
        teamSwitch.setAttribute('aria-checked', state.teamMode ? 'true' : 'false');
        teamsBox.classList.toggle('show', teamMode);
        document.getElementById('team1Names').textContent = state.selected.slice(0, 2).map(nameOf).join(' & ') || '–';
        document.getElementById('team2Names').textContent = state.selected.slice(2, 4).map(nameOf).join(' & ') || '–';

        // Werte fürs Backend
        matchForm.elements.modeType.value = state.modeType;
        matchForm.elements.startMode.value = state.startMode;
        matchForm.elements.endMode.value = state.endMode;
        matchForm.elements.gameType.value = state.gameType;
        matchForm.elements.rounds.value = state.rounds;
        matchForm.elements.teamMode.value = teamMode ? 'true' : 'false';
        playerInputs.innerHTML = '';
        const addHidden = (name, value) => {
            const input = document.createElement('input');
            input.type = 'hidden';
            input.name = name;
            input.value = value;
            playerInputs.appendChild(input);
        };
        state.selected.forEach(id => addHidden('players', id));
        if (teamMode && state.selected.length === MAX_PLAYERS) {
            state.selected.slice(0, 2).forEach(id => addHidden('team1Players', id));
            state.selected.slice(2, 4).forEach(id => addHidden('team2Players', id));
        }

        // Zusammenfassung + Start-Button
        const rules = is501 ? ` · ${LABELS[state.startMode]} · ${LABELS[state.endMode]}${teamMode ? ' · Team' : ''}` : '';
        summary.innerHTML = `<b>${state.selected.length} Spieler</b> · ${LABELS[state.modeType]}${rules} · ${LABELS[state.gameType]} ${state.rounds}`;
        let problem = '';
        if (state.selected.length === 0) problem = 'Mindestens 1 Spieler auswählen';
        else if (teamMode && state.selected.length !== MAX_PLAYERS) problem = 'Team-Modus braucht genau 4 Spieler';
        startButton.disabled = problem !== '';
        startButton.title = problem;

        save();
    }

    function togglePlayer(id) {
        const index = state.selected.indexOf(id);
        if (index >= 0) {
            state.selected.splice(index, 1);
        } else if (state.selected.length < MAX_PLAYERS) {
            state.selected.push(id);
        } else {
            Swal.fire({
                title: 'Ungültige Auswahl',
                text: 'Maximal 4 Spieler sind erlaubt',
                icon: 'error',
                toast: true,
                position: 'top-end',
                timer: 2000,
                showConfirmButton: false
            });
            return;
        }
        render();
    }

    // Spieler anklicken (oder Enter / Leertaste) = auswählen, × = löschen
    playerList.addEventListener('click', async function (e) {
        const li = e.target.closest('.player-item');
        if (!li) return;
        if (e.target.closest('.del')) {
            await deletePlayer(li);
            return;
        }
        togglePlayer(li.dataset.id);
    });
    playerList.addEventListener('keydown', function (e) {
        const li = e.target.closest('.player-item');
        if (!li || e.target !== li || (e.key !== 'Enter' && e.key !== ' ')) return;
        e.preventDefault();
        togglePlayer(li.dataset.id);
    });

    async function deletePlayer(li) {
        const result = await Swal.fire({
            title: 'Spieler löschen?',
            text: `${li.dataset.name} wirklich löschen?`,
            icon: 'warning',
            showCancelButton: true,
            cancelButtonText: 'Abbrechen',
            cancelButtonColor: 'grey',
            confirmButtonText: 'Ja',
            confirmButtonColor: 'red'
        });
        if (!result.isConfirmed) return;

        await fetch(`/dartboard/player/${li.dataset.id}`, { method: 'DELETE' });
        state.selected = state.selected.filter(id => id !== li.dataset.id);
        li.remove();
        render();
    }

    document.getElementById('deleteAllPlayers').addEventListener('click', async () => {
        if (items().length === 0) {
            Swal.fire({ title: 'Fehler', text: 'Es wurden noch keine Spieler hinzugefügt', icon: 'warning' });
            return;
        }
        const result = await Swal.fire({
            title: 'Spieler löschen',
            text: 'Möchten Sie wirklich alle Spieler löschen?',
            icon: 'warning',
            showCancelButton: true,
            cancelButtonText: 'Abbrechen',
            cancelButtonColor: 'grey',
            confirmButtonText: 'Ja',
            confirmButtonColor: 'red'
        });
        if (!result.isConfirmed) return;

        await fetch('/dartboard/players', { method: 'DELETE' });
        state.selected = [];
        save();
        location.reload();
    });

    // Nach "Hinzufügen" lädt die Seite neu -> den neuen Spieler dann automatisch auswählen
    document.getElementById('addPlayerForm').addEventListener('submit', function () {
        state.autoSelectNew = true;
        save();
    });

    // Spielmodus
    document.querySelectorAll('.mode').forEach(btn => btn.addEventListener('click', () => {
        state.modeType = btn.dataset.mode;
        render();
    }));

    // Umschalter Start / Ende / Best of - First to
    document.querySelectorAll('.seg[data-field]').forEach(seg => seg.addEventListener('click', e => {
        const btn = e.target.closest('button');
        if (!btn) return;
        state[seg.dataset.field] = btn.dataset.value;
        render();
    }));

    // Anzahl Legs
    const changeLegs = delta => {
        state.rounds = Math.max(1, Math.min(21, state.rounds + delta));
        render();
    };
    document.getElementById('legsMinus').addEventListener('click', () => changeLegs(-1));
    document.getElementById('legsPlus').addEventListener('click', () => changeLegs(1));

    teamSwitch.addEventListener('click', () => {
        state.teamMode = !state.teamMode;
        render();
    });

    // Sicherheitsprüfung vor dem Absenden
    matchForm.addEventListener('submit', function (e) {
        if (startButton.disabled) {
            e.preventDefault();
            Swal.fire({
                title: 'Match kann nicht starten',
                text: startButton.title,
                icon: 'error',
                toast: true,
                position: 'top-end',
                timer: 2500,
                showConfirmButton: false
            });
        }
    });

    load();
    render();
});
