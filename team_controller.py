from processing_modes import ProcessingModes, Thresholds

class AdaptiveTrafficController:
    def __init__(self, congestion_threshold=8, hysteresis=2):
        """
        Initializes the controller with configurable thresholds.
        - congestion_threshold: queue length above which traffic is considered congested.
        - hysteresis: buffer zone to prevent flickering between states.
        """
        self.high_threshold = congestion_threshold
        # Low threshold is the congestion threshold minus the hysteresis buffer
        self.low_threshold = congestion_threshold - hysteresis

        # Initialize the current state to 'Low'
        self.current_state = "Low"

        # Initialize the processing modes
        self.processing = ProcessingModes(
            Thresholds(
                upper=self.high_threshold,
                lower=self.low_threshold
            )
        )

        # Initialize scheduling variables
        self.last_processed_time = None
        self.last_processed_state = None
        self.last_processing_result = None


    def classify_state(self, queue_length, emergency_flag):
        """
        Classifies the traffic state based on input metrics.
        Rule 1: Emergency has absolute highest priority.
        Rule 2: Congested vs Low uses hysteresis thresholds.
        """
        # Rule 1: Highest priority check
        if emergency_flag:
            self.current_state = "Emergency"
            return self.current_state

        # If emergency ends, reassess the traffic conditions
        if self.current_state == "Emergency":
            if queue_length > self.high_threshold:
                self.current_state = "Congested"
            else:
                self.current_state = "Low"

        # Rule 2: Queue-based classification using hysteresis
        if self.current_state == "Low":
            # Switch to Congested only if queue exceeds high threshold
            if queue_length > self.high_threshold:
                self.current_state = "Congested"
        elif self.current_state == "Congested":
            # Switch back to Low only if queue drops below low threshold
            if queue_length < self.low_threshold:
                self.current_state = "Low"

        return self.current_state

    def process_data(self, data):
        """
        Main execution pipeline for receiving simulation telemetry.
        Does NOT use 'ground_truth_state' to make decisions.
        """
        # 1. Extract inputs (ground_truth_state is ignored for classification)
        sim_time = data.get("time", 0)
        lane_counts = data.get("lane_counts", 0)
        queue_length = data.get("queue_length", 0)
        emergency_flag = data.get("emergency_flag", False)

        # Validate queue length
        if not isinstance(queue_length, (int, float)) or queue_length < 0:
            raise ValueError("Queue length must be a non-negative number")

        # 2. Estimate current state
        previous_state = self.current_state
        estimated_state = self.classify_state(queue_length, emergency_flag)


        # 3. Select processing mode and update interval
        if estimated_state == "Emergency":
            processing_mode = "Full"
            update_interval = 1.0

        elif estimated_state == "Congested":
            processing_mode = "Standard"
            update_interval = 2.0

        else:
            processing_mode = "Light"
            update_interval = 5.0

        # Determine whether processing is required
        should_process = (
            self.last_processed_time is None
            or estimated_state != self.last_processed_state
            or sim_time - self.last_processed_time >= update_interval
        )

        # Execute processing only when required
        if should_process:
            if processing_mode == "Full":
                processing_result = self.processing.process_full(data, previous_state)

            elif processing_mode == "Standard":
                processing_result = self.processing.process_standard(data, previous_state)

            else:
                processing_result = self.processing.process_light(data, previous_state)

            self.last_processed_time = sim_time
            self.last_processed_state = estimated_state
            self.last_processing_result = processing_result

        else:
            processing_result = self.last_processing_result


        # 4. Return results
        return {
            "time": sim_time,
            "estimated_state": estimated_state,
            "selected_mode": processing_mode,
            "update_interval_sec": update_interval,
            "processed": should_process,
            "last_processed_time": self.last_processed_time,
            "processing_result": processing_result,
            "metrics": self.processing.metrics.copy()
        }
