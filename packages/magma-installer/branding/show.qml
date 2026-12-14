/* Magma Linux installer slideshow */
import QtQuick 2.15;
import calamares.slideshow 1.0;

Presentation {
    id: presentation

    Timer {
        interval: 20000
        running: presentation.activatedInCalamares
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    Slide {
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#120a08" }
        Image {
            source: "slide1.png"
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height * 2)
            height: width / 2
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
    }
    Slide {
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#120a08" }
        Image {
            source: "slide2.png"
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height * 2)
            height: width / 2
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
    }
    Slide {
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#120a08" }
        Image {
            source: "slide3.png"
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height * 2)
            height: width / 2
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
    }
    Slide {
        anchors.fill: parent
        Rectangle { anchors.fill: parent; color: "#120a08" }
        Image {
            source: "slide4.png"
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height * 2)
            height: width / 2
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
    }

    function onActivate() { presentation.currentSlide = 0; }
    function onLeave() { }
}
