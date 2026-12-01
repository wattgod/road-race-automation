<?php
/**
 * Roadie Labs — Race Page CTAs on Blog Posts
 *
 * Appends race profile + prep kit CTAs to blog posts that reference
 * specific races in our database.
 *
 * Strategy:
 *   1. the_content filter appends CTA — works for Elementor wp-post pages
 *      (those with _wp_page_template = elementor_header_footer)
 *   2. wp_footer outputs CTA as raw HTML for posts rendered by the
 *      Elementor Theme Builder single-post template (ID 4524), where
 *      the_content modifications are discarded. Detected by
 *      _wp_page_template = 'default'.
 *
 * Deployed via SCP to wp-content/mu-plugins/rl-race-ctas.php
 */

if ( ! defined( 'ABSPATH' ) ) {
    exit;
}

add_filter( 'the_content', 'rl_append_race_cta_filter', 99 );
add_action( 'wp_footer', 'rl_race_cta_footer_fallback', 99 );

function rl_append_race_cta_filter( $content ) {
    // Run on posts and specific high-traffic pages
    $page_cta_ids = array( 5033 ); // the-big-three (3,504 impressions)
    if ( ! is_singular( 'post' ) && ! ( is_singular( 'page' ) && in_array( get_the_ID(), $page_cta_ids, true ) ) ) {
        return $content;
    }
    $cta = rl_build_race_cta();
    if ( $cta ) {
        $content .= $cta;
    }
    return $content;
}

function rl_race_cta_footer_fallback() {
    $page_cta_ids = array( 5033 );
    $is_cta_page = is_singular( 'page' ) && in_array( get_the_ID(), $page_cta_ids, true );
    if ( ! is_singular( 'post' ) && ! $is_cta_page ) {
        return;
    }
    // Posts/pages with elementor_header_footer template render their own Elementor
    // content — the_content filter works for these. Posts with 'default' template
    // or elementor_canvas use the Elementor Theme Builder, which discards
    // the_content modifications. Those need this wp_footer fallback.
    $post_id = get_the_ID();
    $tpl = get_post_meta( $post_id, '_wp_page_template', true );
    if ( $tpl === 'elementor_header_footer' ) {
        return; // the_content filter handles these
    }
    $cta = rl_build_race_cta();
    if ( ! $cta ) {
        return;
    }
    echo '<div id="rl-footer-cta-fallback" style="max-width:800px;margin:0 auto;padding:0 20px 40px;">'
        . $cta
        . '</div>';
}


function rl_build_race_cta() {
    $post_id = get_the_ID();

    $race_map = array(
        3203 => 'maratona-dles-dolomites',
        3749 => 'maratona-dles-dolomites',
        3433 => 'maratona-dles-dolomites',
        1964 => 'maratona-dles-dolomites',
        1923 => 'letape-du-tour',
        3483 => 'strade-bianche-gran-fondo',
        2324 => 'paris-roubaix-challenge',
        3520 => 'paris-roubaix-challenge',
        3796 => 'la-marmotte',
        2065 => 'mallorca-312',
        2790 => 'iron-horse-bicycle-classic',
        2209 => 'tour-of-flanders-sportive',
        2844 => 'tour-of-flanders-sportive',
        3537 => 'tour-of-flanders-sportive',
        3504 => 'quebrantahuesos',
    );

    $names = array(
        'maratona-dles-dolomites'    => 'Maratona dles Dolomites',
        'letape-du-tour'             => "L'Etape du Tour",
        'strade-bianche-gran-fondo'  => 'Gran Fondo Strade Bianche',
        'paris-roubaix-challenge'    => 'Paris-Roubaix Challenge',
        'la-marmotte'                => 'La Marmotte',
        'mallorca-312'               => 'Mallorca 312',
        'iron-horse-bicycle-classic' => 'Iron Horse Bicycle Classic',
        'tour-of-flanders-sportive'  => 'Tour of Flanders Sportive',
        'quebrantahuesos'            => 'Quebrantahuesos',
    );

    if ( isset( $race_map[ $post_id ] ) ) {
        $slug = $race_map[ $post_id ];
        $name = isset( $names[ $slug ] ) ? $names[ $slug ] : ucwords( str_replace( '-', ' ', $slug ) );
        $race_url = "https://roadielabs.com/race/{$slug}/";
        $kit_url  = "https://roadielabs.com/race/{$slug}/prep-kit/";
        return rl_race_cta_html( $name, $race_url, $kit_url );
    }

    if ( $post_id === 2014 ) {
        return rl_hydration_cta_html();
    }

    // High-traffic non-race posts get a general race database CTA
    $general_cta_posts = array( 4060, 3594, 3581, 5033 ); // FasCat review, Nate Wilson, Beckham, Big Three
    if ( in_array( $post_id, $general_cta_posts, true ) ) {
        return rl_general_race_cta_html();
    }

    return null;
}

function rl_race_cta_html( $name, $race_url, $kit_url ) {
    return '<div data-rl-race-cta="1" style="background:#f5f5f0;border:3px solid #555555;padding:24px 28px;margin:40px 0 0;font-family:\'Source Serif 4\',Georgia,serif;">'
        . '<h3 style="margin:0 0 12px;color:#555555;font-size:1.3em;">Racing ' . esc_html( $name ) . '?</h3>'
        . '<p style="margin:0 0 16px;color:#555555;line-height:1.6;">We rated and analyzed 421 road races across 14 dimensions. See how ' . esc_html( $name ) . ' stacks up &mdash; plus grab a free race-day prep kit with pacing, fueling, and equipment checklists.</p>'
        . '<p style="margin:0;">'
        . '<a href="' . esc_url( $race_url ) . '" style="color:var(--rl-color-signal-red);font-weight:700;text-decoration:underline;margin-right:20px;">' . esc_html( $name ) . ' Race Profile &rarr;</a>'
        . '<a href="' . esc_url( $kit_url ) . '" style="color:#333333;font-weight:700;text-decoration:underline;">Free Race Prep Kit &rarr;</a>'
        . '</p></div>';
}

function rl_general_race_cta_html() {
    return '<div data-rl-race-cta="1" style="background:#f5f5f0;border:3px solid #555555;padding:24px 28px;margin:40px 0 0;font-family:\'Source Serif 4\',Georgia,serif;">'
        . '<h3 style="margin:0 0 12px;color:#555555;font-size:1.3em;">Find Your Next Road Race</h3>'
        . '<p style="margin:0 0 16px;color:#555555;line-height:1.6;">We rated and analyzed 421 road races worldwide across 14 dimensions &mdash; gran fondos, sportives, centuries, and more. Search by distance, climbing, region, and more.</p>'
        . '<p style="margin:0;">'
        . '<a href="https://roadielabs.com/road-races/" style="color:var(--rl-color-signal-red);font-weight:700;text-decoration:underline;margin-right:20px;">Browse All 421 Races &rarr;</a>'
        . '<a href="https://roadielabs.com/race/letape-du-tour/" style="color:#333333;font-weight:700;text-decoration:underline;">See: L\'Etape du Tour Profile &rarr;</a>'
        . '</p></div>';
}

function rl_hydration_cta_html() {
    return '<div data-rl-race-cta="1" style="background:#f5f5f0;border:3px solid #555555;padding:24px 28px;margin:40px 0 0;font-family:\'Source Serif 4\',Georgia,serif;">'
        . '<h3 style="margin:0 0 12px;color:#555555;font-size:1.3em;">Race-Specific Hydration Plans</h3>'
        . '<p style="margin:0 0 16px;color:#555555;line-height:1.6;">Our prep kits include personalized hydration and sodium calculators tailored to each race&#039;s climate, distance, and elevation. Get hour-by-hour fueling plans for 421 road races.</p>'
        . '<p style="margin:0;">'
        . '<a href="https://roadielabs.com/road-races/" style="color:var(--rl-color-signal-red);font-weight:700;text-decoration:underline;margin-right:20px;">Browse All 421 Races &rarr;</a>'
        . '<a href="https://roadielabs.com/race/letape-du-tour/prep-kit/" style="color:#333333;font-weight:700;text-decoration:underline;">Example: L\'Etape du Tour Prep Kit &rarr;</a>'
        . '</p></div>';
}
