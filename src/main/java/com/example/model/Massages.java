package com.example.model;

import lombok.Getter;

@Getter
public class Massages {
    private String title;
    private String text;
    private boolean valid;
    // Überworfen: Wurf wird trotzdem gesendet, das Backend setzt die Punkte zurück und beendet die Aufnahme
    private boolean bust;

    public Massages(String title, String text) {
        this.title = title;
        this.text = text;
        this.valid = false;
    }

    public Massages(String title, String text, boolean valid) {
        this.title = title;
        this.text = text;
        this.valid = valid;
    }

    public Massages(String title, String text, boolean valid, boolean bust) {
        this(title, text, valid);
        this.bust = bust;
    }

    public String getTitle() { return title; }
    public String getText() { return text; }
    public boolean isValid() { return valid; }


}
