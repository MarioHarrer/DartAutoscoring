package com.example.model;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

public class Mode501Strategy implements GameModeStrategy{
    @Override
    public int getInitialScore() {
        return 501;
    }

    @Override
    public void processThrow(Match match, UUID playerId, ThrowResult throwResult) {
        GameState gameState = match.getGameState();
        int currentScore = match.getScore(playerId);
        int newScore = currentScore - throwResult.getScore();

        // Überworfen (unter 0, falsches Finish oder Rest 1 bei Double/Master Out)
        if (isBust(match, currentScore, throwResult)) {
            bust(match, playerId);
            return;
        }

        // Check auf Finish
        if (newScore == 0) {
            match.setScore(playerId, 0);
            gameState.setGameover(true);
            match.addWonLeg(playerId);
            return;
        }

        // Regulärer Treffer
        match.setScore(playerId, newScore);
        gameState.setThrowsleft(gameState.getThrowsleft() - 1);
    }

    @Override
    public Massages validateThrow(Match match, UUID playerId, ThrowResult throwResult) {
        int currentScore = match.getScore(playerId);
        int newscore = currentScore - throwResult.getScore();

        // Überworfen: Wurf ist gültig und wird gesendet, die Aufnahme zählt aber nicht
        if (isBust(match, currentScore, throwResult)) {
            int turnStart = turnStartScoreBeforeThrow(match, playerId);
            String reason;
            if (newscore < 0) {
                reason = "Nur noch " + currentScore + " Rest";
            } else if (newscore == 1) {
                reason = "Rest 1 ist nicht auscheckbar";
            } else {
                reason = match.getMode().getEndMode() == EndMode.DOUBLE_OUT
                        ? "Du musst mit Double enden" : "Du musst mit Triple oder Double enden";
            }
            return new Massages("Überworfen!", reason + " – zurück auf " + turnStart + ", nächster Spieler", true, true);
        }

        if (currentScore == 501) {
            switch (match.getMode().getStartMode()) {
                case DOUBLE_IN:
                    if (!throwResult.isDouble()) return new Massages("Ungültiger Wurf", "Du musst mit Double beginnen");
                    break;
                case MASTER_IN:
                    if (!throwResult.isTriple() && !throwResult.isDouble()) return new Massages("Ungültiger Wurf", "Du musst mit Triple oder Double beginnen");
                    break;
            }
        }

        // Falsches Finish und Rest 1 bei Double/Master Out sind oben als Überwurf abgedeckt
        return new Massages("OK", "Wurf erfolgreich", true);
    }

    // Überworfen, wenn der Wurf unter 0 führt, mit falschem Feld auf 0 endet
    // oder bei Double/Master Out genau 1 Rest übrig bleibt (nicht mehr auscheckbar)
    private boolean isBust(Match match, int currentScore, ThrowResult throwResult) {
        int newScore = currentScore - throwResult.getScore();
        if (newScore < 0) return true;
        if (newScore == 0) return !isValidEndThrow(match, throwResult);
        return newScore == 1 && match.getMode().getEndMode() != EndMode.STRAIGHT_OUT;
    }

    // Überwurf: alle Darts dieser Aufnahme zählen nicht -> Punkte auf den Stand vor der Aufnahme,
    // die restlichen Darts verfallen und der nächste Spieler ist dran
    private void bust(Match match, UUID playerId) {
        match.setScore(playerId, match.getTurnStartScore(playerId));
        match.getGameState().setThrowsleft(0);
    }

    // Für die Meldung VOR dem Wurf (der Wurf ist noch nicht gespeichert): Summe der bisherigen Darts dieser Aufnahme zurückrechnen
    private int turnStartScoreBeforeThrow(Match match, UUID playerId) {
        int dartsBefore = 3 - match.getGameState().getThrowsleft();
        List<ThrowSnapshot> history = new ArrayList<>(match.getHistory());
        int index = history.size() - dartsBefore;
        if (dartsBefore <= 0 || index < 0) {
            return match.getScore(playerId);
        }
        Integer score = history.get(index).getScores().get(playerId);
        return score != null ? score : match.getScore(playerId);
    }

    private boolean isValidEndThrow(Match match, ThrowResult throwResult) {
        switch (match.getMode().getEndMode()) {
            case DOUBLE_OUT: return throwResult.isDouble();
            case MASTER_OUT: return throwResult.isTriple() || throwResult.isDouble();
            default: return true;
        }
    }
}
